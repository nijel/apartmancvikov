# Copyright © Michal Čihař <michal@weblate.org>
#
# SPDX-License-Identifier: AGPL-3.0

import logging
from smtplib import SMTPException

from django.conf import settings
from django.contrib import messages
from django.core.mail import EmailMessage
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.formats import number_format
from django.utils.translation import gettext as _
from django.views.generic import FormView, TemplateView
from icalendar import Calendar, Event

from .availability import get_aggregated_booking_periods
from .content import (
    ATTRACTIONS,
    ATTRACTIONS_BY_SLUG,
    CYCLING_TRIPS,
    CYCLING_TRIPS_BY_SLUG,
    SWIMMING_TIPS,
    SWIMMING_TIPS_BY_SLUG,
)
from .forms import ContactInquiryForm
from .restaurants import RESTAURANTS, RESTAURANTS_BY_SLUG
from .site_config import (
    ADDRESS_LOCALITY,
    ADDRESS_POSTAL_CODE,
    ADDRESS_STREET,
    CONTACT_EMAIL,
    CONTACT_PHONE_DISPLAY,
)
from .weather import (
    CHMI_FORECAST_URL,
    METEOBLUE_FORECAST_URL,
    YR_FORECAST_URL,
    get_weather_forecast,
)

logger = logging.getLogger(__name__)


def health(_request):
    """Report that Django can serve requests."""
    return HttpResponse("ok\n", content_type="text/plain")


def page_not_found(request, exception):
    """Render a localized 404 page without metadata for the missing URL."""
    return render(
        request,
        "404.html",
        {
            "canonical_url": "",
            "exception": exception,
            "language_urls": (),
            "x_default_url": "",
        },
        status=404,
    )


def availability_ics(_request):
    """Publish privacy-safe, aggregated availability as an iCalendar feed."""
    calendar = Calendar()
    calendar.add("prodid", "-//apartmancvikov.cz//Availability//CS")
    calendar.add("calscale", "GREGORIAN")
    calendar.add("version", "2.0")
    for period in get_aggregated_booking_periods():
        start = period.start.strftime("%Y%m%d")
        end = period.end.strftime("%Y%m%d")
        event = Event()
        event.add("dtstart", period.start)
        event.add("dtend", period.end)
        event.add("uid", f"obsazenost-{start}-{end}@apartmancvikov.cz")
        event.add("summary", _("Obsazeno"))
        calendar.add_component(event)

    response = HttpResponse(
        calendar.to_ical(),
        content_type="text/calendar; charset=utf-8",
    )
    response["Content-Disposition"] = (
        'inline; filename="apartman-cvikov-obsazenost.ics"'
    )
    return response


def resolve_related_destinations(relations):
    """Resolve curated relations to localized internal links."""
    related_destinations = []
    for relation in relations:
        if relation.target_kind == "attraction":
            target = ATTRACTIONS_BY_SLUG[relation.target_slug]
            url = reverse("attraction_detail", kwargs={"slug": target.slug})
        elif relation.target_kind == "cycling":
            target = CYCLING_TRIPS_BY_SLUG[relation.target_slug]
            url = f"{reverse('cycling')}#cyklotrasa-{target.slug}"
        elif relation.target_kind == "swimming":
            target = SWIMMING_TIPS_BY_SLUG[relation.target_slug]
            url = f"{reverse('swimming')}#{target.slug}"
        elif relation.target_kind == "restaurant":
            target = RESTAURANTS_BY_SLUG[relation.target_slug]
            url = f"{reverse('restaurants')}#{target.slug}"
        else:
            raise ValueError(relation.target_kind)
        related_destinations.append(
            {
                "name": target.name,
                "description": relation.description,
                "kind": relation.target_kind,
                "url": url,
            }
        )
    return tuple(related_destinations)


def group_related_destinations(relations):
    """Group related destinations by their actual type."""
    destinations = resolve_related_destinations(relations)
    return {
        "related_attractions": tuple(
            item for item in destinations if item["kind"] == "attraction"
        ),
        "related_cycling": tuple(
            item for item in destinations if item["kind"] == "cycling"
        ),
        "related_swimming": tuple(
            item for item in destinations if item["kind"] == "swimming"
        ),
        "related_restaurants": tuple(
            item for item in destinations if item["kind"] == "restaurant"
        ),
    }


class HomeView(TemplateView):
    template_name = "index.html"

    def get_context_data(self, **kwargs):
        """Add the compact saved weather forecast to the homepage."""
        context = super().get_context_data(**kwargs)
        context["weather"] = get_weather_forecast()
        return context


class WeatherView(TemplateView):
    template_name = "weather.html"

    def get_context_data(self, **kwargs):
        """Add the full saved forecast and external provider links."""
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "weather": get_weather_forecast(),
                "weather_providers": (
                    ("ČHMÚ", CHMI_FORECAST_URL),
                    ("Meteoblue", METEOBLUE_FORECAST_URL),
                    ("Yr.no", YR_FORECAST_URL),
                ),
            }
        )
        return context


class TripsView(TemplateView):
    template_name = "vylety.html"

    def get_context_data(self, **kwargs):
        """Add all curated attractions to the trips overview."""
        context = super().get_context_data(**kwargs)
        context["attractions"] = ATTRACTIONS
        return context


class CyclingTripsView(TemplateView):
    template_name = "cyklovylety.html"

    def get_context_data(self, **kwargs):
        """Add cycling trips with their related destinations."""
        context = super().get_context_data(**kwargs)
        context["cycling_cards"] = tuple(
            {
                "tip": tip,
                **group_related_destinations(tip.related_trips),
            }
            for tip in CYCLING_TRIPS
        )
        return context


class SwimmingTripsView(TemplateView):
    template_name = "koupani.html"

    def get_context_data(self, **kwargs):
        """Add the curated swimming options to their dedicated guide."""
        context = super().get_context_data(**kwargs)
        context["swimming_tips"] = SWIMMING_TIPS
        context["swimming_cards"] = tuple(
            {
                "tip": tip,
                **group_related_destinations(tip.related_trips),
            }
            for tip in SWIMMING_TIPS
        )
        return context


class RestaurantTipsView(TemplateView):
    template_name = "restaurace.html"

    def get_context_data(self, **kwargs):
        """Add restaurant recommendations grouped by their primary transport."""
        context = super().get_context_data(**kwargs)
        cards = tuple(
            {
                "tip": tip,
                **group_related_destinations(tip.related_trips),
            }
            for tip in RESTAURANTS
        )
        context["walking_restaurants"] = tuple(
            card for card in cards if card["tip"].distance_kind == "walking"
        )
        context["driving_restaurants"] = tuple(
            card for card in cards if card["tip"].distance_kind == "driving"
        )
        return context


class AttractionDetailView(TemplateView):
    template_name = "attraction_detail.html"

    def get_context_data(self, **kwargs):
        """Resolve the attraction and build its structured metadata."""
        context = super().get_context_data(**kwargs)
        try:
            attraction = ATTRACTIONS_BY_SLUG[kwargs["slug"]]
        except KeyError as error:
            raise Http404 from error

        distance = number_format(attraction.distance_km)
        if attraction.driving_distance_km is not None:
            distance_description = _(
                "Autem je nástupní místo od apartmánu vzdálené "
                "%(driving_distance)s km, pěší okruh měří %(distance)s km."
            ) % {
                "driving_distance": number_format(attraction.driving_distance_km),
                "distance": distance,
            }
        elif attraction.distance_kind == "walking_loop":
            distance_description = _(
                "Pěší okruh od apartmánu měří %(distance)s km."
            ) % {"distance": distance}
        elif attraction.distance_kind == "cycling":
            distance_description = _(
                "Cyklistická trasa od apartmánu měří %(distance)s km."
            ) % {"distance": distance}
        elif attraction.distance_kind == "driving":
            distance_description = _(
                "Autem je cíl od apartmánu vzdálený %(distance)s km."
            ) % {"distance": distance}
        else:
            distance_description = _(
                "Přibližně %(distance)s km od Apartmánu Cvikov."
            ) % {"distance": distance}
        if attraction.alternate_distance_km is not None:
            distance_description = _(
                "%(primary)s Kratší varianta „%(label)s“ měří %(distance)s km."
            ) % {
                "primary": distance_description,
                "label": attraction.alternate_distance_label,
                "distance": number_format(attraction.alternate_distance_km),
            }

        context.update(
            {
                "attraction": attraction,
                "attraction_meta_description": (
                    f"{attraction.summary} {distance_description}"
                ),
                **group_related_destinations(attraction.related_trips),
            }
        )
        return context


class InquiryView(FormView):
    template_name = "poptavka.html"
    form_class = ContactInquiryForm

    def get_success_url(self):
        """Return to the inquiry section after successful submission."""
        return reverse("poptavka")

    def form_valid(self, form):
        """Send a valid inquiry or quietly discard a honeypot submission."""
        if not form.is_honeypot_filled:
            inquiry = form.cleaned_data
            body = render_to_string(
                "emails/contact_inquiry.txt",
                {
                    "inquiry": inquiry,
                    "language": self.request.LANGUAGE_CODE,
                },
            )
            email = EmailMessage(
                subject=_("Nová poptávka pobytu z webu Apartmánu Cvikov"),
                body=body,
                from_email=settings.DEFAULT_FROM_EMAIL,
                to=[CONTACT_EMAIL],
                reply_to=[inquiry["email"]],
            )
            try:
                sent = email.send(fail_silently=False)
            except (OSError, SMTPException):
                logger.exception("Contact inquiry e-mail could not be sent")
                form.add_error(
                    None,
                    _(
                        "Poptávku se nepodařilo odeslat. Zkuste to prosím "
                        "později nebo nás kontaktujte přímo e-mailem či telefonem."
                    ),
                )
                return self.form_invalid(form)
            if sent != 1:
                logger.error("Contact inquiry backend did not send a message")
                form.add_error(
                    None,
                    _(
                        "Poptávku se nepodařilo odeslat. Zkuste to prosím "
                        "později nebo nás kontaktujte přímo e-mailem či telefonem."
                    ),
                )
                return self.form_invalid(form)

        messages.success(
            self.request,
            _("Děkujeme, poptávka byla odeslána. Ozveme se vám co nejdříve."),
        )
        return redirect(self.get_success_url())


def robots_txt(_request):
    """Publish crawler rules and point crawlers to the sitemap."""
    content = "\n".join(
        [
            "User-agent: *",
            "Content-Signal: search=yes, ai-input=yes, ai-train=no",
            "Allow: /",
            "Disallow: /admin/",
            f"Sitemap: {settings.SITE_URL}/sitemap.xml",
            "",
        ]
    )
    return HttpResponse(content, content_type="text/plain; charset=utf-8")


def llms_txt(_request):
    """Publish a concise, stable description for language-model agents."""
    content = f"""# Apartmán Cvikov

> A spacious apartment in Cvikov, the gateway to the Lusatian Mountains, for families, hikers, cyclists and work teams.

## Key facts

- Address: {ADDRESS_STREET}, {ADDRESS_POSTAL_CODE} {ADDRESS_LOCALITY}, Czechia
- Spacious 130 m² apartment with 3 bedrooms
- 7 standard beds, 2 additional floor mattresses, maximum capacity 9 guests
- Baby cot available
- 2 bathrooms, equipped kitchen, Wi-Fi, free private parking
- Garden, children's play equipment, pump track and seasonal outdoor pool
- Bike storage, washing machine and dryer
- Shared kitchen and living room for stays with colleagues
- Pets are not accepted
- Phone: {CONTACT_PHONE_DISPLAY}
- Email: {CONTACT_EMAIL}

## Canonical pages

- Czech: {settings.SITE_URL}/cs/
- English: {settings.SITE_URL}/en/
- German: {settings.SITE_URL}/de/
- Family trip guide: {settings.SITE_URL}/cs/vylety/
- Cycling trip guide: {settings.SITE_URL}/cs/vylety/cyklovylety/
- Swimming trip guide: {settings.SITE_URL}/cs/vylety/koupani/
- Recommended restaurants: {settings.SITE_URL}/cs/vylety/restaurace/
- Weather forecast: {settings.SITE_URL}/cs/pocasi/
- Availability: {settings.SITE_URL}/cs/obsazenost/
- Prices and conditions: {settings.SITE_URL}/cs/cenik/
- Contact: {settings.SITE_URL}/cs/kontakt/
- Stay enquiry: {settings.SITE_URL}/cs/poptavka/

## Stay enquiries

The localized stay enquiry page contains a non-binding form. It asks
for name, e-mail, optional phone, arrival and departure dates, numbers of
adults, children aged 3-12 and children under 3, and an optional note. Sending
the form does not confirm a reservation; availability is confirmed by the host.

The trip guide contains individual pages for twenty-one attractions around
Cvikov, seven additional swimming tips and fifteen recommended restaurants. For
changeable admission prices and opening hours, follow the official links on
those pages.
"""
    return HttpResponse(content, content_type="text/plain; charset=utf-8")
