# Copyright © Michal Čihař <michal@weblate.org>
#
# SPDX-License-Identifier: AGPL-3.0

from __future__ import annotations

from datetime import date, datetime, timedelta

from caldav.davclient import get_davclient
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from apartmancvikov.availability import maximum_inquiry_date
from apartmancvikov.models import Booking


def fixup_date(value: date | datetime, *, is_end: bool = False) -> date:
    """Convert iCal date into date object."""
    if isinstance(value, datetime):
        if is_end and value.hour == 0:
            value = value.date() - timedelta(days=1)
        else:
            value = value.date()
    elif is_end:
        value -= timedelta(days=1)
    return value


class Command(BaseCommand):
    help = "refreshes calendar data"

    def handle(self, *args, **options) -> None:  # ruff: ignore[unused-method-parameter]
        """Fetch CalDav calendar and sync to Booking model."""
        verbosity = int(options["verbosity"])
        existing = {booking.uid: booking for booking in Booking.objects.all()}

        with get_davclient(
            username=settings.CALDAV_USER,
            password=settings.CALDAV_PASSWORD,
            url=settings.CALDAV_URL,
        ) as client:
            calendar_url = settings.CALDAV_URL.split("/", 3)[-1]
            calendar = client.calendar(url=f"/{calendar_url}")

            today = timezone.localdate()
            start_date = today.replace(day=1)

            events = calendar.search(
                event=True,
                start=start_date,
                end=maximum_inquiry_date(today) + timedelta(days=1),
            )

            for event in events:
                start = fixup_date(event.component.start)
                end = fixup_date(event.component.end, is_end=True)
                uid = event.component.uid
                if uid not in existing:
                    booking = Booking.objects.create(start=start, end=end, uid=uid)
                    if verbosity > 1:
                        self.stdout.write(f"created: {booking}")
                else:
                    booking = existing[event.component.uid]
                    if booking.start != start or booking.end != end:
                        booking.start = start
                        booking.end = end
                        booking.save()
                        self.stdout.write(f"updated: {booking}")
                    del existing[event.component.uid]

            for booking in existing.values():
                booking.delete()
                self.stdout.write(f"removed: {booking}")
