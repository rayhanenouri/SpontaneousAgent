"""Permission rules in .claude/settings.json: every Apollo tool that writes, spends
credits or starts an agent is denied, whatever the prompt says."""

import json
import re
from pathlib import Path

import pytest

SETTINGS = json.loads((Path(__file__).resolve().parent.parent / ".claude" / "settings.json").read_text())
PERMS = SETTINGS["permissions"]
PREFIX = "mcp__apollo__apollo_"

# Apollo MCP tool names offered to Claude Code on 2026-12-20. When Apollo adds tools,
# add them here: the test then says whether settings.json must deny them.
APOLLO_TOOLS = [
    "account_stages_index",
    "accounts_bulk_create",
    "accounts_create",
    "accounts_search",
    "accounts_update",
    "agent_analyze_performance",
    "agent_draft_sequence_copy",
    "agent_explain_howto",
    "agent_fix_email_deliverability",
    "agent_optimize_sequences",
    "agent_plan_gtm_campaign",
    "agent_poll_task",
    "agent_research_and_analyze",
    "agent_summarize_calls_meetings",
    "analytics_sync_report",
    "autonomous_agents_get_results",
    "autonomous_agents_list",
    "autonomous_agents_update",
    "contact_stages_index",
    "contacts_activity_history",
    "contacts_find_potential_duplicate",
    "contacts_search",
    "context_center_create_product",
    "context_center_create_profile",
    "context_center_show",
    "context_center_show_product",
    "context_center_update_product",
    "context_center_update_product_selection",
    "context_center_update_profile",
    "conversations_get_insights",
    "conversations_get_recording_links",
    "conversations_get_transcript",
    "conversations_search",
    "deals_create",
    "deals_search",
    "deals_show",
    "domain_purchase_index",
    "duplicate_contacts_merge_job",
    "email_account_purchase_index",
    "email_accounts_index",
    "email_validation_validate",
    "emailer_campaigns_activity_feed",
    "emailer_campaigns_remove_or_stop_contact_ids",
    "emailer_campaigns_search",
    "emailer_campaigns_show",
    "emailer_campaigns_step_content",
    "emailer_messages_email_send_status",
    "emailer_messages_get_content",
    "emailer_messages_search",
    "emailer_schedules_index",
    "feedback_log",
    "fields_index",
    "labels_add_entity_ids_to_label_names",
    "labels_create",
    "labels_index",
    "labels_remove_entity_ids_from_label_names",
    "labels_update",
    "mixed_people_api_search",
    "organizations_enrich",
    "organizations_job_postings",
    "organizations_lookup",
    "people_match",
    "phone_calls_create",
    "phone_calls_search",
    "phone_calls_update",
    "phone_validation_validate",
    "prompts_suggest",
    "survey_submit",
    "tasks_bulk_create",
    "tasks_complete",
    "tasks_create",
    "tasks_search",
    "tasks_show",
    "tasks_skip",
    "tasks_update",
    "usage_stats_credit_usage_stats",
    "users_api_profile",
    "users_search",
    "webhook_result_show",
    "website_visitor_domain_tracker_add_domain",
    "website_visitor_domain_tracker_delete_domain",
    "website_visitor_domain_tracker_edit_domain",
    "website_visitor_domain_tracker_index",
    "website_visitor_domain_tracker_install_script",
    "website_visitors_domain_aggregates",
]

# Creates, updates, deletes, merges, buys, sends, spends credits (enrich, validate) or starts
# an agent / sequence. agent_poll_task only reads the result of a task already started.
WRITES = re.compile(
    r"_(bulk_)?create|_update|_delete|_merge|_complete|_skip|_remove|_add|_edit|_install|"
    r"_validate|_submit|_log$|_enrich|_send(?!_status)|_approve|_run_now|_connect|_purchase_create|"
    r"^agent_(?!poll_task$)|^sequences_"
)
ALLOWED = {"mixed_people_api_search", "usage_stats_credit_usage_stats", "users_api_profile"}
ASK = {"people_match"}


def apollo(names):
    return {n.removeprefix(PREFIX) for n in names if n.startswith(PREFIX)}


@pytest.mark.parametrize("tool", sorted(t for t in APOLLO_TOOLS if WRITES.search(t)))
def test_every_writing_apollo_tool_is_denied(tool):
    assert tool in apollo(PERMS["deny"])


def test_allowed_apollo_tools_are_the_three_read_only_ones():
    assert apollo(PERMS["allow"]) == ALLOWED
    assert not any(WRITES.search(t) for t in ALLOWED)


def test_people_match_needs_approval_for_each_call():
    assert apollo(PERMS["ask"]) == ASK


def test_no_tool_is_both_allowed_and_denied():
    lists = [set(PERMS[k]) for k in ("allow", "ask", "deny")]
    assert not (lists[0] & lists[1]) and not (lists[0] & lists[2]) and not (lists[1] & lists[2])


def test_read_only_tools_are_not_denied():
    """The deny list stays targeted: searches, lookups and listings are not blocked."""
    for tool in (
        "contacts_search",
        "organizations_lookup",
        "agent_poll_task",
        "emailer_messages_search",
        "emailer_messages_email_send_status",
    ):
        assert tool not in apollo(PERMS["deny"])


def test_send_scripts_still_need_approval():
    assert "Bash(python scripts/send.py *)" in PERMS["ask"]
    assert "Bash(python scripts/send_draft.py *)" in PERMS["ask"]
