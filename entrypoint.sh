#!/bin/bash

set -e

# PostgreSQL connection, taken from environment variables
: ${HOST:=${DB_PORT_5432_TCP_ADDR:='postgres-runtime'}}
: ${PORT:=${DB_PORT_5432_TCP_PORT:=1920}}
: ${USER:=${DB_ENV_POSTGRES_USER:=${POSTGRES_USER:='odoo'}}}
: ${PASSWORD:=${DB_ENV_POSTGRES_PASSWORD:=${POSTGRES_PASSWORD:='odoo'}}}

# Build a runtime odoo.conf under /tmp with the credentials injected from the
# environment. The mounted config file is left untouched, so passwords are never
# written to disk.
ODOO_RC=/tmp/odoo-runtime.conf
cp /etc/odoo/odoo.conf "$ODOO_RC"
sed -i "s|^db_password\s*=.*|db_password = ${PASSWORD}|" "$ODOO_RC"
if [ -n "${ODOO_ADMIN_PASSWD}" ]; then
    sed -i "s|^admin_passwd\s*=.*|admin_passwd = ${ODOO_ADMIN_PASSWD}|" "$ODOO_RC"
fi
export ODOO_RC

# Install the project's extra Python dependencies, if any.
# etc/pip-wheels/ (filled by `cache-pip-wheels`) holds a wheel for every package
# of requirements.txt built for this exact image. With it the container starts
# without internet and a rollback reinstalls the same versions. If the cache is
# missing or incomplete, pip falls back to the package index.
REQS=/etc/odoo/requirements.txt
WHEELS=/etc/odoo/pip-wheels
if [ -f "$REQS" ] && grep -qvE '^[[:space:]]*(#|$)' "$REQS"; then
    if ls "$WHEELS"/*.whl >/dev/null 2>&1 \
        && pip3 install --quiet --no-index --find-links "$WHEELS" -r "$REQS"; then
        echo "requirements.txt installed from the local wheel cache."
    else
        pip3 install -r "$REQS"
    fi
fi

# Optional system packages, one per line in etc/apt-packages.txt (e.g. unixodbc).
# Installed only when one is missing, i.e. once per new container; a restart
# does not repeat it. Non-fatal: Odoo starts even if apt cannot be reached.
# Log rotation is NOT done here: the host rotates logs/ (see install.sh), so the
# image needs neither cron nor logrotate and starts without apt.
APT_LIST=/etc/odoo/apt-packages.txt
if [ -f "$APT_LIST" ]; then
    APT_PKGS=$(grep -vE '^[[:space:]]*(#|$)' "$APT_LIST" | tr -s '[:space:]' ' ')
    APT_MISSING=""
    for pkg in $APT_PKGS; do
        dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q "install ok installed" \
            || APT_MISSING="$APT_MISSING $pkg"
    done
    if [ -n "$APT_MISSING" ]; then
        # Odoo 12-14 images are based on Debian Buster (EOL): its repositories
        # moved to archive.debian.org.
        if grep -q "buster" /etc/apt/sources.list 2>/dev/null; then
            sed -i \
                -e 's|http://deb.debian.org/debian buster |http://archive.debian.org/debian buster |g' \
                -e 's|http://deb.debian.org/debian-security|http://archive.debian.org/debian-security|g' \
                -e 's|http://security.debian.org/debian-security|http://archive.debian.org/debian-security|g' \
                /etc/apt/sources.list
            sed -i '/buster-updates/d' /etc/apt/sources.list
        fi
        echo "Installing system packages:$APT_MISSING"
        apt-get update -qq && apt-get install -y -qq --no-install-recommends $APT_MISSING || true
    fi
fi

DB_ARGS=()
function check_config() {
    param="$1"
    value="$2"
    if grep -q -E "^\s*\b${param}\b\s*=" "$ODOO_RC" ; then
        value=$(grep -E "^\s*\b${param}\b\s*=" "$ODOO_RC" |cut -d " " -f3|sed 's/["\n\r]//g')
    fi;
    DB_ARGS+=("--${param}")
    DB_ARGS+=("${value}")
}
check_config "db_host" "$HOST"
check_config "db_port" "$PORT"
check_config "db_user" "$USER"
check_config "db_password" "$PASSWORD"

case "$1" in
    -- | odoo)
        shift
        if [[ "$1" == "scaffold" ]] ; then
            exec odoo "$@"
        else
            wait-for-psql.py ${DB_ARGS[@]} --timeout=30
            exec odoo "$@" "${DB_ARGS[@]}"
        fi
        ;;
    -*)
        wait-for-psql.py ${DB_ARGS[@]} --timeout=30
        exec odoo "$@" "${DB_ARGS[@]}"
        ;;
    *)
        exec "$@"
esac

exit 1
