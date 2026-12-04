# wifi auto-login into c-beam
Parse freeradius log to do some strange things based on that input.

We use it to annouce member of c-base to the on-board system. *opt-in*

Contains:
    wifi_login.py - pipe cat who logs you in
    wifi_login.rsyslog.conf - rsyslog config
    wifi_login.supervisord - supervisor config
    wifilogin.service - systemd unit, alternative to supervisor
    .env.example - template for the settings

## Configuration
The LDAP server and the c-beam RPC url are not part of the script. They are
read from a `.env` file next to wifi_login.py, or from the file named in
`$WIFI_LOGIN_ENV`. Variables set in the environment win over the file.
See `.env.example` for the settings.

The systemd unit loads the same settings from `/etc/wifilogin.env`, so no
`.env` next to the script is needed there.

## How to install it
Needs Python 3 with python-ldap and jsonrpclib (or jsonrpclib-pelix), on
Debian/Ubuntu:
    apt install python3-ldap python3-jsonrpclib-pelix

freeradius server must use syslog interface to log.
Change your radiusd.conf to following:
    log {
        destination = syslog
        logdir = syslog
        file = ${logdir}/radius.log
        syslog_facility = daemon
    }
+ simple install
    #!/bin/sh
    mkfifo /var/run/rsyslog-freeradius.pipe
    chmod og-rwx /var/run/rsyslog-freeradius.pipe
    cp wifi_login.py /usr/local/bin/
    cp .env.example /usr/local/bin/.env   # then fill in your hosts
    chmod og-rwx /usr/local/bin/.env
    cp wifi_login.rsyslog.conf /etc/rsyslog.d/
    cp wifi_login.supervisor.conf /etc/supervisor/conf.d/
    /etc/init.d/supervisor restart
    /etc/init.d/rsyslog reload

+ with systemd instead of supervisor
    cp wifilogin.service /etc/systemd/system/
    cp .env.example /etc/wifilogin.env   # then fill in your hosts
    chmod og-rwx /etc/wifilogin.env
    systemctl daemon-reload
    systemctl enable --now wifilogin.service

## ToDo
  * use a ldap field for opt-in
  * use accounting instead of auth to annouce users
  * logoff based on accounting infomation?!

