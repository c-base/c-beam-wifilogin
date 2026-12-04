#!/usr/bin/env python3
"""Meldet erfolgreiche WLAN-Logins aus dem FreeRADIUS-Log an c-beam.

Liest die Logzeilen aus einer Named Pipe, die rsyslog befuellt, und ruft fuer
jeden Benutzer, der das per LDAP-Attribut wuenscht, wifi_login auf c-beam auf.

LDAP-Server und c-beam-URL kommen aus der .env neben dem Script (anderer Pfad
ueber WIFI_LOGIN_ENV) oder aus der Umgebung, siehe .env.example.
"""
import logging
import os
import re
import sys

import jsonrpclib
import ldap
from ldap.filter import escape_filter_chars

LOG = logging.getLogger('wifi_login')

RADIUS_PIPE = '/var/run/rsyslog-freeradius.pipe'

ENV_FILE = os.environ.get('WIFI_LOGIN_ENV') or os.path.join(
    os.path.dirname(os.path.realpath(__file__)), '.env')
SETTINGS = ('LDAP_URI', 'LDAP_BASEDN', 'CBEAM_URL')
CONFIG = {}

LDAP_NAME_ATTR = 'uid'
LDAP_WLAN_ATTR = 'wlanPresence'

# Benutzer, die unabhaengig vom LDAP-Attribut immer angemeldet werden
MANUAL_USERS = ()

# Benutzername in den eckigen Klammern nach "Login OK", MAC
# (Calling-Station-Id) hinter "cli"; fehlt sie, bleibt mac None. Beispiel:
# 'Sun Aug 12 04:27:51 2012 : Auth: Login OK: [lynxis] (from client intern port 0 cli 00-22-5F-DD-22-11)'
LOGIN_REGEX = re.compile(
    r'.*Login OK: \[(?P<username>[^\]]*)'
    r'(?:.*\bcli (?P<mac>[0-9A-Fa-f:.-]+))?')


def setup_logging(debug=False):
    level = logging.DEBUG if debug else logging.INFO
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
    LOG.setLevel(level)
    LOG.addHandler(handler)


def read_env_file(path):
    """Liest KEY=VALUE-Zeilen, Leerzeilen und #-Kommentare werden ignoriert."""
    values = {}
    if not os.path.exists(path):
        return values
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('\'"')
    return values


def load_config():
    """Fuellt CONFIG aus der .env, Variablen der Umgebung haben Vorrang."""
    values = read_env_file(ENV_FILE)
    for key in SETTINGS:
        if key in os.environ:
            values[key] = os.environ[key]
    missing = [key for key in SETTINGS if not values.get(key)]
    if missing:
        sys.exit("missing settings: %s (set them in %s or in the environment)"
                 % (', '.join(missing), ENV_FILE))
    CONFIG.update((key, values[key]) for key in SETTINGS)


def get_ldap_attr(ldapfilter, attr):
    """Liefert den Wert von attr, wenn der Filter genau einen Eintrag trifft."""
    connection = ldap.initialize(CONFIG['LDAP_URI'])
    entries = connection.search_s(
        CONFIG['LDAP_BASEDN'], ldap.SCOPE_SUBTREE, ldapfilter, [attr])
    if len(entries) == 1 and len(entries[0][1]) == 1:
        value = entries[0][1][attr][0]
        # python-ldap liefert unter Python 3 Bytes
        if isinstance(value, bytes):
            value = value.decode('utf-8')
        return value
    return None


def user_wants_wlan_presence(user):
    # der Name kommt ungeprueft aus dem Radius-Log, "*" waere sonst ein Wildcard
    ldapfilter = "(%s=%s)" % (LDAP_NAME_ATTR, escape_filter_chars(user))
    value = get_ldap_attr(ldapfilter, LDAP_WLAN_ATTR)
    LOG.debug("%s of %s is %s", LDAP_WLAN_ATTR, user, value)
    return value == 'TRUE'


def normalize_mac(mac):
    """00-22-5F-DD-22-11, 0022.5fdd.2211, 00225fdd2211 -> 00:22:5f:dd:22:11"""
    digits = re.sub('[^0-9a-f]', '', mac.lower())
    if len(digits) != 12:
        return mac
    return ':'.join(digits[i:i+2] for i in range(0, 12, 2))


def handle_line(cbeam, line):
    match = LOGIN_REGEX.match(line)
    if not match:
        return

    LOG.info("Tick found a radius line with user info")
    user = match.group('username').lower()
    mac = match.group('mac')
    if mac:
        login_args = (user, normalize_mac(mac))
    else:
        LOG.warning("no mac found in radius line for user %s", user)
        login_args = (user,)

    if user in MANUAL_USERS:
        LOG.debug("user %s is in manual list", user)
    elif user_wants_wlan_presence(user):
        LOG.debug("user %s over ldap", user)
    else:
        return

    try:
        LOG.info(cbeam.wifi_login(*login_args))
    except Exception as e:
        LOG.error("exception caught: %r", e)


def main():
    setup_logging()
    load_config()

    if not os.path.exists(RADIUS_PIPE):
        os.mkfifo(RADIUS_PIPE)

    # c-beam spricht JSON-RPC 1.0. Die Version geht direkt an den Server,
    # weil jsonrpclib-pelix ein gesetztes jsonrpclib.config.version ignoriert.
    cbeam = jsonrpclib.Server(CONFIG['CBEAM_URL'], version=1.0)

    while True:
        # open() blockiert, bis rsyslog die Pipe zum Schreiben oeffnet.
        # Schliesst rsyslog sie (z.B. beim Reload), liefert readline() ''
        # und die Pipe wird neu geoeffnet, statt in einer Schleife zu drehen.
        with open(RADIUS_PIPE, 'r') as pipe:
            for line in iter(pipe.readline, ''):
                handle_line(cbeam, line)
        LOG.info("radius pipe was closed by the writer, reopening")


if __name__ == '__main__':
    main()
