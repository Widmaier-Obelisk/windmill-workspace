# Personal assistant calendar refresh

The hourly job fetches seven days of Outlook availability, then submits only
busy intervals to the dashboard's authenticated SQLite ingestion endpoint.
If any day fails, nothing is submitted. The dashboard retains its last good
snapshot on failed submissions.

## Windmill configuration

- `f/infrastructure/outlook_ics_url` is the existing Outlook secret.
- `f/infrastructure/personal_assistant_calendar_endpoint` is the verified
  Tailscale HTTPS dashboard URL followed by `/api/calendar/snapshots`.
  The script pins the approved endpoint and refuses redirects.
- `f/infrastructure/personal_assistant_calendar_token` is a secret matching
  the GitHub Actions secret `ASSISTANT_CALENDAR_TOKEN` used by the dashboard
  deployment.

After deploying the reviewed changes in both repositories, run the job once
and confirm it returns `stored` and the dashboard reports a fresh calendar.
A repeat of the same snapshot may return `unchanged`. The worker needs network
access to the approved tailnet endpoint. No shared data mount is required for
this job. Do not remove the old snapshot until the new path is verified.

The job does not log the Outlook URL, token, or event details.
