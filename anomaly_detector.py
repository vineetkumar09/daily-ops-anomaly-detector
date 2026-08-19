"""
Daily Ops Anomaly Detector
---------------------------
Reads a daily operational metrics CSV, statistically detects anomalies
(z-score based), compares against a persistent log to find genuinely NEW
anomalies (not already known from previous runs), and emails an HTML
report — either listing new anomalies, or confirming a clean run with
historical context.

Manually triggered (run this script yourself); not on a schedule (yet).
"""

import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders

import pandas as pd
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------
DATA_FILE = "data/daily_ops_metrics.csv"
LOG_FILE = "data/anomaly_log.csv"
METRICS = ["daily_active_users", "revenue", "api_cost", "error_rate", "new_signups"]
ZSCORE_THRESHOLD = 3  # anything beyond this, in either direction, is an anomaly

load_dotenv()
EMAIL_ADDRESS = os.getenv("EMAIL_ADDRESS")
EMAIL_APP_PASSWORD = os.getenv("EMAIL_APP_PASSWORD")


# ---------------------------------------------------------------------------
# SEVERITY
# ---------------------------------------------------------------------------
def get_severity(zscore: float) -> str:
    """Bucket a z-score into Watch / Warning / Critical based on magnitude."""
    abs_z = abs(zscore)
    if abs_z >= 8:
        return "Critical"
    elif abs_z >= 5:
        return "Warning"
    else:
        return "Watch"


# ---------------------------------------------------------------------------
# DETECTION
# ---------------------------------------------------------------------------
def detect_anomalies(df: pd.DataFrame) -> list[dict]:
    """Calculate a z-score per metric and flag anything beyond the threshold."""
    anomalies = []
    for col in METRICS:
        mean = df[col].mean()
        std = df[col].std()
        df[col + "_zscore"] = (df[col] - mean) / std

        flagged = df[df[col + "_zscore"].abs() > ZSCORE_THRESHOLD]
        for _, row in flagged.iterrows():
            anomalies.append({
                "date": row["date"].date(),
                "metric": col,
                "value": row[col],
                "zscore": round(row[col + "_zscore"], 2),
                "severity": get_severity(row[col + "_zscore"]),
            })
    return anomalies


# ---------------------------------------------------------------------------
# LOG: figure out what's genuinely new, then append the full findings
# ---------------------------------------------------------------------------
def load_log() -> pd.DataFrame:
    if os.path.exists(LOG_FILE):
        log_df = pd.read_csv(LOG_FILE)
        log_df["date"] = pd.to_datetime(log_df["date"]).dt.date
        return log_df
    return pd.DataFrame(columns=["date", "metric", "value", "zscore", "severity", "run_timestamp"])


def find_new_anomalies(anomalies_found: list[dict], log_df: pd.DataFrame) -> list[dict]:
    known_pairs = set(zip(log_df["date"], log_df["metric"]))
    return [a for a in anomalies_found if (a["date"], a["metric"]) not in known_pairs]


def append_to_log(anomalies_found: list[dict], log_df: pd.DataFrame) -> pd.DataFrame:
    if not anomalies_found:
        return log_df
    run_timestamp = pd.Timestamp.now().isoformat()
    this_run_df = pd.DataFrame(anomalies_found)
    this_run_df["run_timestamp"] = run_timestamp
    updated_log = pd.concat([log_df, this_run_df], ignore_index=True)
    updated_log.to_csv(LOG_FILE, index=False)
    return updated_log


# ---------------------------------------------------------------------------
# EMAIL
# ---------------------------------------------------------------------------
SEVERITY_COLORS = {"Critical": "#DC2626", "Warning": "#D97706", "Watch": "#CA8A04"}


def build_email_body(new_anomalies: list[dict], log_df: pd.DataFrame) -> tuple[str, str]:
    """Returns (subject, html_body). Adapts based on whether anything is new."""
    if new_anomalies:
        label = "Anomaly" if len(new_anomalies) == 1 else "Anomalies"
        subject = f"⚠️ {len(new_anomalies)} New {label} Detected in Daily Ops Metrics"

        rows_html = ""
        for a in new_anomalies:
            color = SEVERITY_COLORS[a["severity"]]
            rows_html += f"""
            <tr>
                <td style="padding:8px; border-bottom:1px solid #eee;">{a['date']}</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">{a['metric']}</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">{a['value']}</td>
                <td style="padding:8px; border-bottom:1px solid #eee;">{a['zscore']}</td>
                <td style="padding:8px; border-bottom:1px solid #eee; color:{color}; font-weight:bold;">{a['severity']}</td>
            </tr>
            """
        html_body = f"""
        <html><body style="font-family: Arial, sans-serif; color:#111;">
            <h2>⚠️ {len(new_anomalies)} New {label} Detected</h2>
            <table style="border-collapse: collapse; width:100%;">
                <tr style="background:#f5f5f5; text-align:left;">
                    <th style="padding:8px;">Date</th><th style="padding:8px;">Metric</th>
                    <th style="padding:8px;">Value</th><th style="padding:8px;">Z-Score</th>
                    <th style="padding:8px;">Severity</th>
                </tr>
                {rows_html}
            </table>
        </body></html>
        """
    else:
        total_on_record = len(log_df)
        most_recent = log_df.sort_values("date").iloc[-1] if not log_df.empty else None
        subject = "✅ No New Anomalies — Daily Ops Metrics Clean"
        recent_line = (
            f"Most recent anomaly on record: {most_recent['date']} "
            f"({most_recent['metric']}, {most_recent['severity']})."
            if most_recent is not None else "No anomalies on record yet."
        )
        html_body = f"""
        <html><body style="font-family: Arial, sans-serif; color:#111;">
            <h2>✅ No New Anomalies Found</h2>
            <p>Everything looks normal on this run.</p>
            <p>{total_on_record} anomalies on record historically. {recent_line}</p>
        </body></html>
        """
    return subject, html_body


def attach_file(msg: MIMEMultipart, filepath: str) -> None:
    with open(filepath, "rb") as f:
        part = MIMEBase("application", "octet-stream")
        part.set_payload(f.read())
    encoders.encode_base64(part)
    part.add_header("Content-Disposition", f"attachment; filename={os.path.basename(filepath)}")
    msg.attach(part)


def send_email(subject: str, html_body: str) -> None:
    msg = MIMEMultipart()
    msg["From"] = EMAIL_ADDRESS
    msg["To"] = EMAIL_ADDRESS
    msg["Subject"] = subject
    msg.attach(MIMEText(html_body, "html"))
    attach_file(msg, LOG_FILE)

    with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as server:
        server.starttls()
        server.login(EMAIL_ADDRESS, EMAIL_APP_PASSWORD)
        server.send_message(msg)


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main():
    df = pd.read_csv(DATA_FILE)
    df["date"] = pd.to_datetime(df["date"])

    anomalies_found = detect_anomalies(df)
    print(f"\n--- {len(anomalies_found)} ANOMALIES DETECTED (this run's full scan) ---")
    for a in anomalies_found:
        print(a)

    log_df = load_log()
    new_anomalies = find_new_anomalies(anomalies_found, log_df)
    print(f"\n--- {len(new_anomalies)} NEW (not previously logged) ---")
    for a in new_anomalies:
        print(a)

    log_df = append_to_log(anomalies_found, log_df)

    subject, html_body = build_email_body(new_anomalies, log_df)
    send_email(subject, html_body)
    print(f"\n✅ Email sent — subject: {subject}")


if __name__ == "__main__":
    main()
