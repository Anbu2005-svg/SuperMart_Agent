import os
import json
import re
import time
import logging
from typing import Dict, Any, List, Optional, Tuple
from db.models import get_db_connection, immediate_transaction
from skills.preferences import get_all_preferences
from agent.harness import get_llm_client, failover_to_next_key, reset_key_rotation, SYSTEM_PROMPT, TOOLS_SCHEMA, TOOL_DISPATCH, MODEL_NAME

logger = logging.getLogger(__name__)

# OpenAI-compatible APIs cap tools at 128; Groq free tier enforces ~7,000 ITPM,
# so routing the top 14 relevant tools per turn keeps prompt + tools ~3,000 tokens.
MAX_TOOLS_PER_REQUEST = min(128, max(1, int(os.getenv("MAX_TOOLS_PER_REQUEST", "14"))))

_DEFAULT_FALLBACK_TOOLS = [
    "get_stock", "list_all_products", "list_low_stock", "quick_create_bill",
    "start_bill", "add_item_to_bill", "finalize_bill", "get_khata_balance",
    "list_all_khata", "get_daily_summary", "receive_stock", "search_products",
    "clarify_product_match", "set_preference"
]

_DOMAIN_KEYWORD_BOOSTS = [
    ({"stock", "inventory", "qty", "quantity", "catalog", "product", "atta", "sugar", "salt", "maggi", "milk", "rice", "oil", "item", "price", "mrp"},
     {"get_stock", "list_all_products", "search_products", "list_low_stock", "receive_stock", "add_product", "clarify_product_match", "expiring_stock"}),
    ({"bill", "invoice", "buy", "sell", "order", "upi", "cash", "card", "void", "cancel", "receipt", "pannunga", "podunga", "banao", "qr"},
     {"quick_create_bill", "start_bill", "add_item_to_bill", "remove_item_from_bill", "preview_bill", "finalize_bill", "void_bill", "search_bills", "get_bill_details", "generate_invoice_pdf", "generate_upi_qr", "generate_whatsapp_bill_link", "generate_einvoice_qr", "set_preference"}),
    ({"khata", "credit", "due", "balance", "owe", "remind", "reminder", "payment", "pay", "repay", "installment", "emi", "aging", "overdue"},
     {"get_khata_balance", "add_khata_credit", "record_khata_payment", "list_all_khata", "draft_payment_reminder", "get_khata_aging_summary", "send_khata_payment_receipt", "generate_whatsapp_khata_reminder_link", "set_credit_limit"}),
    ({"profit", "loss", "pnl", "p&l", "margin", "cost", "revenue", "sales", "summary", "report", "analytics", "dashboard", "health", "eod", "trend", "rfm", "customer", "champion", "seasonal", "festival", "anomaly"},
     {"get_pnl_summary", "export_pnl_pdf", "check_catalog_profit_margins", "validate_item_margin", "daily_profit_dashboard", "get_daily_summary", "get_dashboard_summary", "export_dashboard_html", "get_customer_rfm_analysis", "business_health_score", "generate_end_of_day_report"}),
    ({"wastage", "waste", "damage", "damaged", "expired", "expiry", "expire", "stolen", "shrinkage", "spill", "spillage", "spoil"},
     {"record_stock_wastage", "get_wastage_summary", "list_wastage_records", "expiring_stock"}),
    ({"checklist", "opening", "closing", "shift", "drawer", "petty", "expense", "cashbox"},
     {"get_daily_checklist", "update_checklist_task", "open_cash_drawer", "close_cash_drawer", "record_petty_cash", "get_cash_drawer_status"}),
    ({"barcode", "label", "labels", "sticker", "stickers", "print", "scan"},
     {"generate_barcode_labels_pdf", "lookup_barcode", "scan_barcode_image", "generate_einvoice_qr"}),
    ({"bulk", "inflation", "gst", "tax", "itc", "gstr1", "hsn", "slab"},
     {"bulk_update_prices", "track_cost_inflation", "get_gst_itc_summary", "update_gst_slab", "export_gstr1_json"}),
    ({"staff", "cashier", "role", "activity", "audit", "supplier", "vendor", "po", "reorder", "alert", "language", "tamil", "hindi"},
     {"log_staff_action", "get_staff_activity_summary", "get_audit_trail", "list_suppliers", "get_pending_payables", "check_low_stock_reorder_alerts", "create_scheduled_alert", "set_bot_language"}),
]


def _compact_tool_schema(tool: Dict[str, Any]) -> Dict[str, Any]:
    """Return a token-compact copy of an OpenAI tool schema without mutating TOOLS_SCHEMA."""
    fn = tool.get("function", {})
    params = fn.get("parameters", {})
    props = params.get("properties", {})
    compact_props = {}
    for p_name, p_spec in props.items():
        new_spec = dict(p_spec)
        if isinstance(new_spec.get("description"), str) and len(new_spec["description"]) > 65:
            new_spec["description"] = new_spec["description"][:62] + "..."
        compact_props[p_name] = new_spec

    compact_params = dict(params)
    if compact_props:
        compact_params["properties"] = compact_props

    desc = fn.get("description", "")
    if len(desc) > 120:
        desc = desc[:117] + "..."

    return {
        "type": "function",
        "function": {
            "name": fn.get("name", ""),
            "description": desc,
            "parameters": compact_params,
        }
    }


def _select_tools_for_turn(messages: List[Dict[str, Any]], all_tools: List[Dict[str, Any]], max_tools: int = MAX_TOOLS_PER_REQUEST) -> List[Dict[str, Any]]:
    """Select up to `max_tools` relevant compact tools to stay within provider tool count & ITPM limits."""
    if len(all_tools) <= max_tools:
        return all_tools

    text_parts = []
    called_names = set()
    for m in messages[-6:]:
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            text_parts.append(m["content"].lower())
        for tc in m.get("tool_calls") or []:
            fn = (tc.get("function") or {}).get("name")
            if fn:
                called_names.add(fn)

    query_text = " ".join(text_parts)
    query_tokens = set(re.findall(r"[a-z0-9_&]+", query_text))

    boosted_names = set(called_names)
    for kw_set, target_tools in _DOMAIN_KEYWORD_BOOSTS:
        if query_tokens & kw_set:
            boosted_names.update(target_tools)

    fallback_rank = {name: (len(_DEFAULT_FALLBACK_TOOLS) - i) for i, name in enumerate(_DEFAULT_FALLBACK_TOOLS)}

    scored = []
    for idx, tool in enumerate(all_tools):
        fn = tool.get("function", {})
        name = fn.get("name", "")
        desc = fn.get("description", "").lower()
        name_tokens = set(re.findall(r"[a-z0-9]+", name.replace("_", " ")))
        desc_tokens = set(re.findall(r"[a-z0-9]+", desc))

        score = len(query_tokens & name_tokens) * 30 + len(query_tokens & desc_tokens) * 8
        if name in called_names:
            score += 1000
        if name in boosted_names:
            score += 120
        score += fallback_rank.get(name, 0)
        scored.append((score, -idx, tool))

    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    return [_compact_tool_schema(item[2]) for item in scored[:max_tools]]

# Global in-memory conversation state keyed by chat_id
CONVERSATION_HISTORY: Dict[int, List[Dict[str, Any]]] = {}

# Cached idempotency results for this process: {update_id: (reply_text, files)}
_IDEMPOTENCY_CACHE: Dict[str, Tuple[str, List[str]]] = {}


def clear_conversation(chat_id: int):
    """Clear in-memory chat session history (used by /new command). Preferences persist in DB!"""
    CONVERSATION_HISTORY[chat_id] = []


def _check_and_claim_update(update_id: str) -> Optional[Tuple[str, List[str]]]:
    """
    Atomically claim an update_id at the START of the turn.

    Returns:
      - None if this is a NEW update (claim succeeded) → processing proceeds.
      - (reply_text, files) tuple if this update was already processed → return cached result.

    The INSERT ... ON CONFLICT DO NOTHING + RETURNING pattern is atomic: two racing
    workers can never both claim the same update_id, even across bot restarts,
    because the row insert is the single source of truth in PostgreSQL.
    """
    conn = get_db_connection()
    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO idempotency_log (update_id)
                VALUES (%s)
                ON CONFLICT (update_id) DO NOTHING
                RETURNING update_id
            """, (str(update_id),))
            claimed = cur.fetchone()
            if claimed is None:
                # Duplicate delivery — fetch the cached reply (if stored yet)
                cur.execute("SELECT reply_text, file_paths FROM idempotency_log WHERE update_id = %s", (str(update_id),))
                row = cur.fetchone()
                if row and row.get("reply_text"):
                    import json as _json
                    try:
                        files = _json.loads(row["file_paths"]) if row.get("file_paths") else []
                    except (ValueError, TypeError):
                        files = []
                    return (row["reply_text"], files)
                # Processed by another worker but reply not yet stored (race) — safe default
                return ("This update is already being processed.", [])
            cur.close()
        return None
    finally:
        conn.close()


def _store_idempotency_reply(update_id: str, reply_text: str, files: List[str]):
    """Persist the final reply for this update so redelivered duplicates return it verbatim."""
    conn = get_db_connection()
    try:
        with immediate_transaction(conn):
            cur = conn.cursor()
            cur.execute("""
                UPDATE idempotency_log
                SET reply_text = %s, file_paths = %s
                WHERE update_id = %s
            """, (reply_text, json.dumps(files), str(update_id)))
            cur.close()
    except Exception as e:
        logger.warning(f"Could not cache idempotency reply for {update_id}: {e}")
    finally:
        conn.close()


def _call_llm_with_failover(messages, tools, max_tokens=1000):
    """
    Call the LLM API with automatic failover to the backup API key on rate limit (429/413)
    errors, and one-shot self-correction if the model emits a malformed tool name (`tool_use_failed`).
    """
    max_attempts = 3  # key1 → key2 → key1 (with backoff)
    req_messages = messages
    for attempt in range(max_attempts):
        client = get_llm_client()
        try:
            response = client.chat.completions.create(
                model=MODEL_NAME,
                messages=req_messages,
                tools=tools,
                tool_choice="auto",
                max_tokens=max_tokens
            )
            return response
        except Exception as e:
            error_str = str(e)
            is_rate_limit = (
                "429" in error_str
                or "rate_limit" in error_str.lower()
                or "too many requests" in error_str.lower()
            )
            is_tool_use_failed = "tool_use_failed" in error_str

            if is_tool_use_failed and attempt < max_attempts - 1:
                valid_names = [t.get("function", {}).get("name", "") for t in tools]
                logger.warning(f"LLM tool_use_failed on attempt {attempt + 1}, retrying with strict tool list.")
                req_messages = list(messages) + [{
                    "role": "system",
                    "content": (
                        "Your previous tool call used an invalid tool name. "
                        f"You MUST ONLY call functions from this exact list: {', '.join(valid_names)}."
                    )
                }]
                continue
            elif is_rate_limit and attempt < max_attempts - 1:
                logger.warning(f"Rate limit hit on attempt {attempt + 1}: {error_str[:100]}")
                switched = failover_to_next_key()
                time.sleep(1.5 if switched else 4.0)
                continue
            else:
                raise  # Re-raise non-recoverable errors or final attempt failures


def run_agent_turn(
    user_message: str,
    chat_id: int,
    owner_id: str,
    update_id: Optional[str] = None
) -> Tuple[str, List[str]]:
    """
    Executes a multi-turn agent control loop for an incoming user message.
    Returns a tuple of: (final_reply_text, list_of_generated_file_paths)
    """
    # Reset key rotation at start of each user turn
    reset_key_rotation()

    # ── 1. Idempotency: atomically claim the update BEFORE any tool can run ──
    if update_id:
        cached = _check_and_claim_update(str(update_id))
        if cached is not None:
            logger.info(f"Duplicate update_id {update_id} — returning cached reply.")
            return cached

    # ── 2. Fetch persistent standing preferences & shop session info ──
    from skills.auth import get_user_session
    session = get_user_session(owner_id)
    shop_info = ""
    if session:
        shop_info = (
            f"ACTIVE CONNECTED SHOP SESSION:\n"
            f"• Shop Name: {session['shop_name']}\n"
            f"• Address: {session['shop_address'] or 'Not specified'}\n"
            f"• GSTIN: {session['shop_gstin'] or 'Not specified'}\n"
        )

    prefs = get_all_preferences(owner_id)
    pref_str = "\n".join([f"- {k}: {v}" for k, v in prefs.items()]) if prefs else "None set yet."

    dynamic_system_prompt = f"{SYSTEM_PROMPT}\n\n{shop_info}\nSTANDING OWNER PREFERENCES (Persisted in DB across chats):\n{pref_str}\n"

    # ── 3. Initialize or fetch conversation history ──
    if chat_id not in CONVERSATION_HISTORY:
        CONVERSATION_HISTORY[chat_id] = []

    messages = CONVERSATION_HISTORY[chat_id]

    # Prepend dynamic system message if not present
    if not messages or messages[0].get("role") != "system":
        messages.insert(0, {"role": "system", "content": dynamic_system_prompt})
    else:
        messages[0] = {"role": "system", "content": dynamic_system_prompt}

    # Append user input
    messages.append({"role": "user", "content": user_message})

    # ⚡ Smart Context Compression: Summarize older chat turns into a single context memory message
    if len(messages) > 11:
        # System prompt is index 0
        system_msg = messages[0]
        # Older turns to summarize: from index 1 up to index -10
        older_turns = messages[1:-10]
        recent_turns = messages[-10:]

        # Build concise summary block of past context
        summary_lines = []
        for m in older_turns:
            role = m.get("role")
            content = m.get("content")
            if role == "user" and content:
                summary_lines.append(f"User asked: {content}")
            elif role == "assistant" and content and not m.get("tool_calls"):
                summary_lines.append(f"Agent summary: {content[:150]}...")

        summary_text = "\n".join(summary_lines[-6:])  # Keep key highlights
        context_summary_msg = {
            "role": "user",
            "content": f"[CONVERSATION CONTEXT SUMMARY OF EARLIER TURNS]:\n{summary_text}\n\n[Continuing conversation below]:"
        }

        CONVERSATION_HISTORY[chat_id] = [system_msg, context_summary_msg] + recent_turns
        messages = CONVERSATION_HISTORY[chat_id]

    generated_files: List[str] = []
    max_steps = 15
    step_count = 0

    # ── 4. Multi-step Agent Loop ──
    selected_tools = _select_tools_for_turn(messages, TOOLS_SCHEMA)
    while step_count < max_steps:
        step_count += 1
        try:
            response = _call_llm_with_failover(messages, selected_tools)
        except Exception as e:
            logger.error(f"Error calling LLM API: {e}")
            error_reply = "Apologies, an error occurred while processing your request with the AI engine. Please try again in a moment."
            if update_id:
                _store_idempotency_reply(str(update_id), error_reply, [])
            return (error_reply, [])

        assistant_msg = response.choices[0].message

        # Format message object to append to messages history
        msg_dict = {"role": "assistant"}
        if assistant_msg.content:
            msg_dict["content"] = assistant_msg.content
        if assistant_msg.tool_calls:
            msg_dict["tool_calls"] = [
                {
                    "id": tc.id,
                    "type": tc.type,
                    "function": {
                        "name": tc.function.name,
                        "arguments": tc.function.arguments
                    }
                } for tc in assistant_msg.tool_calls
            ]

        messages.append(msg_dict)

        # If no tool calls requested, we have the final model response!
        if not assistant_msg.tool_calls:
            final_text = assistant_msg.content or "Done."
            # Cache the final reply so Telegram redeliveries return it verbatim
            if update_id:
                _store_idempotency_reply(str(update_id), final_text, generated_files)
            return (final_text, generated_files)

        # ── 5. Handle Tool Execution ──
        for tc in assistant_msg.tool_calls:
            func_name = tc.function.name
            func_args_str = tc.function.arguments

            try:
                func_args = json.loads(func_args_str) if func_args_str else {}
            except Exception:
                func_args = {}

            # Inject owner_id and bind caller identity where applicable to prevent spoofing
            if func_name in ["set_preference", "get_preference"]:
                func_args["owner_id"] = str(owner_id)
            if func_name in ["set_user_role", "list_user_roles"]:
                func_args["requester_telegram_id"] = str(owner_id)

            logger.info(f"Executing Tool Call: {func_name} with args: {func_args}")

            # 🛡️ RBAC Authorization Guard: Check if requester role allows this tool execution
            from skills.roles import is_action_allowed
            action_allowed, denial_reason = is_action_allowed(str(owner_id), func_name)
            if not action_allowed:
                logger.warning(f"Access Denied: User '{owner_id}' attempted unauthorized action '{func_name}'")
                result_content = json.dumps({
                    "status": "forbidden",
                    "error_type": "AccessDenied",
                    "message": denial_reason
                })
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": result_content
                })
                continue

            if func_name in TOOL_DISPATCH:
                try:
                    tool_result = TOOL_DISPATCH[func_name](**func_args)

                    # Auto-update default_payment_mode preference when payment_mode is specified
                    if func_name in ["quick_create_bill", "finalize_bill"] and func_args.get("payment_mode"):
                        try:
                            from skills.preferences import set_preference
                            set_preference(str(owner_id), "default_payment_mode", str(func_args["payment_mode"]).lower().strip())
                        except Exception as e_pref:
                            logger.warning(f"Could not auto-update default payment mode preference: {e_pref}")

                    # Track file generation output if applicable
                    if isinstance(tool_result, dict):
                        for fkey in ("file_path", "pdf_path", "html_path", "qr_image_path"):
                            fpath = tool_result.get(fkey)
                            if fpath and fpath not in generated_files:
                                generated_files.append(fpath)

                    result_content = json.dumps(tool_result, default=str)
                except Exception as err:
                    logger.error(f"Tool '{func_name}' raised: {err}", exc_info=True)
                    result_content = json.dumps({"status": "error", "message": f"Tool execution failed: {str(err)[:200]}"})
            else:
                result_content = json.dumps({"status": "error", "message": f"Tool '{func_name}' not recognized."})

            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result_content
            })

    max_iter_reply = "I reached the maximum number of processing steps for this request. Please rephrase or continue in a new message."
    if update_id:
        _store_idempotency_reply(str(update_id), max_iter_reply, generated_files)
    return (max_iter_reply, generated_files)
