"""Subtle, practical styling for the Sai Air Cool back-office console.

Avoids decorative gradients, shadows, or AI-template tropes. Keeps tables,
forms, and evidence panels dense, legible, and easy to scan all day.
"""

from __future__ import annotations

import html

CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500;600&display=swap');

  html, body, [class*="css"] {
    font-family: "IBM Plex Sans", "Segoe UI", system-ui, -apple-system, sans-serif;
    color: #1F2428;
  }

  code, pre, .mono {
    font-family: "IBM Plex Mono", "Consolas", monospace;
  }

  /* Ensure wide desktop layout clears Streamlit's fixed top bar cleanly */
  [data-testid="stMainBlockContainer"],
  .block-container {
    padding-top: 3.1rem !important;
    padding-bottom: 2rem !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    max-width: 1460px !important;
    width: 100% !important;
  }

  /* Compact sidebar so the main workspace gets maximum room on laptops too */
  section[data-testid="stSidebar"] {
    border-right: 1px solid #D9D7D0;
    background-color: #EFEEEA;
    min-width: 235px !important;
    max-width: 255px !important;
  }
  section[data-testid="stSidebar"] .block-container {
    padding-top: 1.1rem;
    padding-left: 1rem;
    padding-right: 1rem;
  }

  .sf-brand {
    padding-bottom: 0.9rem;
    margin-bottom: 0.9rem;
    border-bottom: 1px solid #D5D2CA;
  }
  .sf-brand-name {
    font-size: 1.02rem;
    font-weight: 600;
    letter-spacing: -0.01em;
    color: #1F2428;
    line-height: 1.25;
  }
  .sf-brand-sub {
    font-size: 0.78rem;
    color: #5C646B;
    margin-top: 0.15rem;
  }

  /* Page header — override Streamlit default h1 sizing cleanly */
  .sf-header {
    display: block;
    padding-bottom: 0.65rem;
    margin-bottom: 0.95rem;
    border-bottom: 1px solid #D9D7D0;
  }
  h1.sf-title {
    font-size: 1.42rem !important;
    font-weight: 600 !important;
    letter-spacing: -0.015em !important;
    line-height: 1.25 !important;
    color: #1F2428 !important;
    margin: 0 0 0.18rem 0 !important;
    padding: 0 !important;
    white-space: nowrap;
  }
  p.sf-sub {
    font-size: 0.85rem !important;
    color: #5C646B !important;
    margin: 0 !important;
    line-height: 1.35 !important;
  }

  /* Compact flat metric strip — force 5 balanced columns on desktop */
  .sf-kpi-row {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    border: 1px solid #D9D7D0;
    background: #FFFFFF;
    margin-bottom: 1.15rem;
  }
  @media (max-width: 900px) {
    .sf-kpi-row { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  .sf-kpi {
    padding: 0.78rem 0.95rem;
    border-right: 1px solid #E5E3DC;
  }
  .sf-kpi:last-child {
    border-right: none;
  }
  .sf-kpi-label {
    font-size: 0.72rem;
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #636B72;
  }
  .sf-kpi-value {
    font-size: 1.48rem;
    font-weight: 600;
    color: #1F2428;
    font-variant-numeric: tabular-nums;
    margin-top: 0.12rem;
    line-height: 1.15;
  }
  .sf-kpi-note {
    font-size: 0.74rem;
    color: #6F777E;
    margin-top: 0.18rem;
  }

  /* Flat bordered panel */
  .sf-panel {
    background: #FFFFFF;
    border: 1px solid #D9D7D0;
    padding: 0.9rem 1rem;
    margin-bottom: 0.9rem;
  }
  .sf-panel-title {
    font-size: 0.76rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #4E565D;
    margin-bottom: 0.55rem;
    padding-bottom: 0.35rem;
    border-bottom: 1px solid #ECEAE4;
  }

  /* Verbatim WhatsApp-style raw message box (plain neutral, not bubbly) */
  .sf-msg-box {
    background: #FAF9F6;
    border-left: 3px solid #1D4E5F;
    border-top: 1px solid #E4E2DC;
    border-right: 1px solid #E4E2DC;
    border-bottom: 1px solid #E4E2DC;
    padding: 0.55rem 0.75rem;
    margin-bottom: 0.5rem;
    font-family: "IBM Plex Mono", "Consolas", monospace;
    font-size: 0.84rem;
    color: #1F2428;
    white-space: pre-wrap;
  }
  .sf-msg-meta {
    font-family: "IBM Plex Sans", "Segoe UI", sans-serif;
    font-size: 0.72rem;
    color: #636B72;
    margin-bottom: 0.25rem;
  }

  /* Status chips */
  .sf-chip {
    display: inline-block;
    padding: 0.12rem 0.48rem;
    font-size: 0.72rem;
    font-weight: 500;
    border: 1px solid transparent;
    border-radius: 2px;
    line-height: 1.4;
    white-space: nowrap;
  }
  .sf-chip-ok { background: #EAF4EE; color: #245C3E; border-color: #C7E2D2; }
  .sf-chip-warn { background: #FDF4E3; color: #7A4F08; border-color: #EED8AE; }
  .sf-chip-err { background: #FBEAEA; color: #8A2C2C; border-color: #ECCACA; }
  .sf-chip-info { background: #E9F1F4; color: #1D4E5F; border-color: #C4D8E0; }
  .sf-chip-neutral { background: #EEF0F2; color: #414B52; border-color: #D7DCE0; }

  /* Subtle validation check row */
  .sf-check {
    display: flex;
    gap: 0.6rem;
    padding: 0.36rem 0;
    border-bottom: 1px solid #F0EEE9;
    font-size: 0.84rem;
    align-items: flex-start;
  }
  .sf-check:last-child { border-bottom: none; }
  .sf-check-tag {
    min-width: 44px;
    text-align: center;
    font-family: "IBM Plex Mono", "Consolas", monospace;
    font-size: 0.68rem;
    font-weight: 500;
    padding: 0.1rem 0.25rem;
    border-radius: 2px;
    text-transform: uppercase;
  }
  .sf-tag-pass { background: #EAF4EE; color: #245C3E; }
  .sf-tag-warn { background: #FDF4E3; color: #7A4F08; }
  .sf-tag-fail { background: #FBEAEA; color: #8A2C2C; }

  /* Subtle buttons */
  div.stButton > button {
    border-radius: 3px;
    font-weight: 500;
    font-size: 0.84rem;
  }
  div.stButton > button[kind="primary"] {
    background-color: #1D4E5F;
    border-color: #1D4E5F;
    color: #FFFFFF;
  }
  div.stButton > button[kind="primary"]:hover {
    background-color: #163D4A;
    border-color: #163D4A;
  }

  /* Compact table headers */
  .sf-sidebar-note {
    font-size: 0.74rem;
    color: #5C646B;
    line-height: 1.4;
    padding: 0.55rem 0.65rem;
    background: #E7E5DE;
    border: 1px solid #D5D2CA;
    margin-top: 0.8rem;
  }

  /* Hide Streamlit deploy chrome so it feels like an internal desk tool */
  #MainMenu { visibility: hidden; }
  footer { visibility: hidden; }
  [data-testid="stDeployButton"],
  [data-testid="stAppDeployButton"],
  .stDeployButton,
  header[data-testid="stHeader"] {
    background: transparent !important;
  }
  [data-testid="stDeployButton"],
  [data-testid="stAppDeployButton"],
  .stDeployButton {
    display: none !important;
  }
</style>
"""


def status_chip(label: str, raw_status: str | None = None) -> str:
    key = (raw_status or label or "").lower()
    if key in {"verified", "exact", "ready_for_approval", "eligible_for_automation", "closed", "synced", "pass", "confirmed"}:
        cls = "sf-chip-ok"
    elif key in {"missing_information", "needs_clarification", "probable", "pending", "warn", "needs_grouping_review", "info_requested", "on hold", "on_hold"}:
        cls = "sf-chip-warn"
    elif key in {"failed", "conflict", "multiple", "no_match", "rejected", "requires_manual_intervention", "crm_failed", "escalated", "fail", "cancelled"}:
        cls = "sf-chip-err"
    elif key in {"approved", "awaiting_review", "submitting", "submitted", "open"}:
        cls = "sf-chip-info"
    else:
        cls = "sf-chip-neutral"
    return f'<span class="sf-chip {cls}">{html.escape(label)}</span>'


def pretty_label(value: str | None) -> str:
    if not value:
        return "—"
    return value.replace("_", " ").capitalize()
