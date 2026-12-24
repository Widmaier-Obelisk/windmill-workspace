# Personal assistant calendar refresh

The hourly job fetches seven days of Outlook availability, then submits only
busy intervals to the dashboard's authenticated SQLite ingestion endpoint.
If any day fails, nothing is submitted. The dashboard retains its last good
snapshot on failed submissions.

## Windmill configuration

- `f/infrastructure/outlook_ics_url` is the existing Outlook secret.
- `f/infrastructure/personal_assistant_calendar_endpoint` must be
  `http://personal-assistant:8765/api/calendar/snapshots`. The script pins
  this exact Docker-network endpoint and refuses redirects.
- `f/infrastructure/personal_assistant_calendar_token` is a secret matching
  the GitHub Actions secret `ASSISTANT_CALENDAR_TOKEN` used by the dashboard
  deployment.

After deploying the reviewed changes in both repositories, run the job once
and confirm it returns `stored` and the dashboard reports a fresh calendar.
A repeat of the same snapshot may return `unchanged`. The worker must join the dashboard's dedicated internal Docker network
`personal-assistant-calendar`. Retain its existing `orchestration` network.
The dashboard Compose deployment creates the network. In the infrastructure
Compose file add it to the worker's networks and declare it as external:

```yaml
services:
  windmill-worker:
    networks:
      - orchestration
      - personal-assistant-calendar
networks:
  personal-assistant-calendar:
    external: true
```

Recreate the worker after the dashboard creates the network. HTTP traffic
inside this network is unencrypted; trust the Docker host and attach only the
required services. No shared data mount is required for this job. Do not remove the old snapshot until the new path is verified.

The job does not log the Outlook URL, token, or event details.

