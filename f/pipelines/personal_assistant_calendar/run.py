# requirements:
# wmill

"""Windmill job: refresh the dashboard's seven-day Outlook snapshot hourly."""
import hashlib
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen
from zoneinfo import ZoneInfo

import wmill

TZ = ZoneInfo("America/New_York")
# SHA-256 of the dedicated Docker-network endpoint. Update only with the routing configuration.
ENDPOINT_PIN = "9ac57a9c6a113ede8cae6d7f1603c49bc6b31274c0c84415003213b9c14bf7f1"


def fetch_day(day: date, published_url: str) -> dict:
    parts = [part for part in urlsplit(published_url).path.split("/") if part]
    if len(parts) < 3:
        raise RuntimeError("Calendar URL is invalid.")
    calendar_id = "/".join(parts[-3:-1])
    base_url = f"https://outlook.cloud.microsoft/owa/published/{calendar_id}/service.svc"
    session_id = str(uuid.uuid4())

    def call(action: str, body: dict | None = None, index: int = 0) -> dict:
        payload = {
            "__type": f"{action}JsonRequest:#Exchange",
            "Header": {
                "__type": "JsonRequestHeaders:#Exchange",
                "RequestServerVersion": "V2018_01_08",
                "TimeZoneContext": {
                    "__type": "TimeZoneContext:#Exchange",
                    "TimeZoneDefinition": {
                        "__type": "TimeZoneDefinitionType:#Exchange",
                        "Id": "Eastern Standard Time",
                    },
                },
            },
        }
        if body:
            payload["Body"] = body
        request = Request(
            f"{base_url}?action={action}&app=PublishedCalendar&n={index}", data=b"", method="POST",
            headers={
                "Content-Type": "application/json; charset=utf-8", "Accept": "application/json",
                "Action": action, "Origin": "https://outlook.cloud.microsoft",
                "X-Req-Source": "PublishedCalendar", "X-OWA-SessionId": session_id,
                "X-OWA-ActionSource": action, "X-OWA-Canary": "X-OWA-CANARY_cookie_is_null_or_empty",
                "X-OWA-UrlPostData": quote(json.dumps(payload)),
            },
        )
        try:
            with urlopen(request, timeout=15) as response:
                return json.load(response)
        except HTTPError as error:
            # Classify only known markers. Never log the URL, headers or body.
            try:
                body_sample = error.read(4096).lower()
            except OSError:
                body_sample = b""
            markers = (b"proxy", b"cloudflare", b"access denied", b"microsoft", b"exchange", b"outlook")
            hints = ",".join(marker.decode() for marker in markers if marker in body_sample) or "none"
            content_type = (error.headers.get("Content-Type", "").split(";")[0].lower()
                            if error.headers else "")
            kind = content_type if content_type in ("text/html", "application/json", "text/plain") else "other"
            raise RuntimeError(f"Outlook {action} failed (HTTP {error.code}; response={kind}; hints={hints}).") from None
        except URLError as error:
            raise RuntimeError(f"Outlook {action} connection failed ({type(error.reason).__name__}).") from None
        except (TimeoutError, OSError, ValueError) as error:
            raise RuntimeError(f"Outlook {action} failed ({type(error).__name__}).") from None

    try:
        session = call("GetAnonymousCalendarSessionData")
        folder_id = session["Body"]["CalendarFolder"]["FolderId"]["Id"]
        response = call("FindItem", {
            "__type": "FindItemRequest:#Exchange",
            "ParentFolderIds": [{"__type": "FolderId:#Exchange", "Id": folder_id}],
            "ItemShape": {"__type": "ItemResponseShape:#Exchange", "BaseShape": "IdOnly"},
            "Traversal": "Shallow",
            "Paging": {"__type": "CalendarPageView:#Exchange",
                       "StartDate": f"{day.isoformat()}T00:00:00.000",
                       "EndDate": f"{day.isoformat()}T23:59:59.999"},
        }, index=2)
        root = response["Body"]["ResponseMessages"]["Items"][0]["RootFolder"]
        if not root["IncludesLastItemInRange"]:
            raise RuntimeError(f"Incomplete calendar response for {day}.")
        events = []
        for event in root["Items"] or []:
            status = event["FreeBusyType"]
            if status == "Free":
                continue
            start = datetime.fromisoformat(event["Start"].replace("Z", "+00:00")).astimezone(TZ)
            end = datetime.fromisoformat(event["End"].replace("Z", "+00:00")).astimezone(TZ)
            if start.date() > day or end <= datetime.combine(day, datetime.min.time(), TZ):
                continue
            events.append({"status": status, "start": start.isoformat(), "end": end.isoformat()})
        events.sort(key=lambda item: item["start"])
        return {"date": day.isoformat(), "events": events}
    except RuntimeError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError):
        raise RuntimeError(f"Invalid calendar response for {day}.") from None


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def submit_snapshot(snapshot: dict, endpoint: str, token: str) -> str:
    if (not isinstance(endpoint, str)
            or hashlib.sha256(endpoint.encode()).hexdigest() != ENDPOINT_PIN):
        raise RuntimeError("Calendar endpoint does not match the approved dashboard.")
    if not isinstance(token, str) or not token or any(c in token for c in "\r\n"):
        raise RuntimeError("Configure the calendar ingestion secret.")
    request = Request(endpoint, data=json.dumps(snapshot).encode("utf-8"), method="POST",
                      headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            data = response.read(4097)
        if len(data) > 4096:
            raise ValueError("Response too large")
        result = json.loads(data)
        if not isinstance(result, dict) or result.get("status") not in ("stored", "unchanged"):
            raise ValueError("Unexpected response")
        return result["status"]
    except HTTPError as error:
        raise RuntimeError(f"Calendar ingestion failed (HTTP {error.code}).") from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise RuntimeError("Calendar ingestion connection or response failed.") from None


def main():
    published_url = wmill.get_variable("f/infrastructure/outlook_ics_url")
    endpoint = wmill.get_variable("f/infrastructure/personal_assistant_calendar_endpoint")
    token = wmill.get_variable("f/infrastructure/personal_assistant_calendar_token")
    if not published_url or not endpoint or not token:
        raise RuntimeError("Configure the Outlook URL, calendar endpoint and token in Windmill.")
    today = datetime.now(TZ).date()
    days = [fetch_day(today + timedelta(days=offset), published_url) for offset in range(7)]
    snapshot = {"version": 1, "example": False, "timezone": str(TZ),
                "generated_at": datetime.now(timezone.utc).isoformat(), "days": days}
    status = submit_snapshot(snapshot, endpoint, token)
    return {"status": status, "days": len(days), "generated_at": snapshot["generated_at"]}

