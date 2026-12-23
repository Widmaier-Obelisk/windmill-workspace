# Personal assistant calendar refresh

This hourly Windmill job uses the same Outlook published-calendar API logic as `work-calendar` in the `personal-assistant` repository. It fetches seven days of busy/free intervals and atomically replaces the snapshot only after every day succeeds.

## Required Windmill setup

1. Create the secret variable `f/infrastructure/outlook_ics_url` and put the existing `OUTLOOK_ICS_URL` value in it. Do not commit or print the value.
2. Add this bind mount to the Windmill worker service, then recreate the worker:

   ```yaml
   - /home/john/services/bespoke/personal-assistant/data:/data/personal-assistant
   ```

3. Ensure the worker's runtime user can write to the mounted directory.

The job writes `/data/personal-assistant/calendar.json`, which is the dashboard's persistent file. The job logs only the refresh result, not calendar events or the published URL.

This script is copied into the Windmill workspace because Windmill runs each Python script as an isolated job. Keep the implementation aligned with `work_calendar.py` and `sync_calendar.py` in `personal-assistant`.
