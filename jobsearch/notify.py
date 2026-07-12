"""Optional notifications: email (SMTP) and Slack webhook."""

from __future__ import annotations

import logging
import smtplib
from email.mime.text import MIMEText

import requests

from .models import Job

log = logging.getLogger("jobsearch.notify")


def _digest_text(jobs: list[Job], limit: int = 25) -> str:
    lines = []
    for job in jobs[:limit]:
        loc = job.location or ("Remote" if job.remote else "—")
        lines.append(f"[{job.score}] {job.title} — {job.company} ({loc})\n    {job.url}")
    return "\n".join(lines)


def send_email(jobs: list[Job], cfg: dict) -> None:
    if not jobs:
        return
    host = cfg.get("smtp_host")
    if not host:
        log.info("Email notify skipped: smtp_host not configured.")
        return
    port = int(cfg.get("smtp_port", 587))
    user = cfg.get("smtp_user", "")
    password = cfg.get("smtp_password", "")
    sender = cfg.get("from") or user
    recipients = cfg.get("to", [])
    if isinstance(recipients, str):
        recipients = [recipients]
    if not recipients:
        log.info("Email notify skipped: no recipients configured.")
        return

    body = f"{len(jobs)} matching jobs found.\n\n{_digest_text(jobs, cfg.get('limit', 25))}"
    msg = MIMEText(body)
    msg["Subject"] = cfg.get("subject", f"[JobSearch] {len(jobs)} new matches")
    msg["From"] = sender
    msg["To"] = ", ".join(recipients)

    try:
        with smtplib.SMTP(host, port, timeout=30) as server:
            server.starttls()
            if user and password:
                server.login(user, password)
            server.sendmail(sender, recipients, msg.as_string())
        log.info("Email digest sent to %s", recipients)
    except Exception as exc:
        log.warning("Email notify failed: %s", exc)


def send_slack(jobs: list[Job], cfg: dict) -> None:
    if not jobs:
        return
    webhook = cfg.get("webhook_url")
    if not webhook:
        log.info("Slack notify skipped: webhook_url not configured.")
        return
    limit = int(cfg.get("limit", 15))
    text = f"*{len(jobs)} matching jobs found*\n" + _digest_text(jobs, limit)
    try:
        requests.post(webhook, json={"text": text}, timeout=20)
        log.info("Slack digest sent.")
    except requests.RequestException as exc:
        log.warning("Slack notify failed: %s", exc)


def dispatch(jobs: list[Job], notify_cfg: dict) -> None:
    if not notify_cfg:
        return
    email_cfg = notify_cfg.get("email", {})
    if email_cfg.get("enabled"):
        send_email(jobs, email_cfg)
    slack_cfg = notify_cfg.get("slack", {})
    if slack_cfg.get("enabled"):
        send_slack(jobs, slack_cfg)
