#!/usr/bin/env bash
set -euo pipefail

database=$1
compose_files=(-f compose.yml)
case "$database" in
    sqlite3) vendor=sqlite ;;
    postgresql)
        vendor=postgresql
        compose_files+=(-f compose.postgresql.yml)
        ;;
    *) exit 2 ;;
esac

export DJANGO_SECRET_KEY=apartmancvikov-container-smoke-test
export APARTMANCVIKOV_DB_ENGINE=sqlite3
export APARTMANCVIKOV_DB_PASSWORD=apartmancvikov-container-smoke-test
export APARTMANCVIKOV_HTTPS=0
export APARTMANCVIKOV_PORT=0
export APARTMANCVIKOV_IMAGE=${APARTMANCVIKOV_IMAGE:-apartmancvikov:local}

compose() {
    docker compose --env-file /dev/null --project-name "apartmancvikov-smoke-$database-$$" "${compose_files[@]}" "$@"
}

cleanup() {
    local status=$?
    if [ "$status" -ne 0 ]; then
        compose logs || true
    fi
    compose down --volumes
    return "$status"
}
trap cleanup EXIT

refresh_base_url() {
    base_url="http://$(compose port web 8000)"
}

compose up --wait --wait-timeout 90 --no-build
refresh_base_url
test "$(curl --fail --silent --show-error "$base_url/healthz")" = ok
for language in cs en de; do
    page=$(curl --fail --silent --show-error "$base_url/$language/")
    grep -Fq "<html lang=\"$language\"" <<< "$page"
done
stylesheet=$(grep -m1 -oE '/static/style\.[[:xdigit:]]+\.css' <<< "$page")
responsive_image=$(grep -m1 -oE '/static/responsive/[^ "]+\.webp' <<< "$page" | sed -n '1p')
for asset in "$stylesheet" "$responsive_image"; do
    curl --fail --silent --show-error "$base_url$asset" --output /dev/null
done
sitemap=$(curl --fail --silent --show-error "$base_url/sitemap.xml")
grep -Fq 'hreflang="de"' <<< "$sitemap"

calendar=$(curl --fail --silent --show-error "$base_url/obsazenost.ics")
grep -Fq 'BEGIN:VCALENDAR' <<< "$calendar"
compose exec -T web python manage.py shell -c \
    "from django.db import connection; from apartmancvikov.models import Booking; assert connection.vendor == '$vendor'; Booking.objects.create(uid='container-smoke', start='2040-01-02', end='2040-01-04')"

compose up --wait --wait-timeout 90 --no-build --force-recreate --no-deps web
refresh_base_url
calendar=$(curl --fail --silent --show-error "$base_url/obsazenost.ics")
grep -Fq 'UID:obsazenost-20400102-20400104@apartmancvikov.cz' <<< "$calendar"
