#!/bin/sh
# The bundled broker with ESP nodes (docker-compose.esp.yml): runs before the broker, at every start.
# The nodes' password can be read from any board, so their account gets its own topics and nothing else.
# Every other account of the broker keeps what it had.
set -eu
umask 077
dir=${MQTT_DATA:-/mosquitto/data}
passwd=$dir/passwd acl=$dir/esp-acl conf=${MQTT_CONF:-/mosquitto/config/mosquitto.conf}

fail() { echo "ESP nodes: $*" >&2; exit 1; }
for pair in "$MQTT_USERNAME $ESP_MQTT_USERNAME" "$MQTT_USERNAME $ESP_NODE_MQTT_USERNAME" "$ESP_MQTT_USERNAME $ESP_NODE_MQTT_USERNAME"; do
  [ "${pair% *}" != "${pair#* }" ] || fail "MQTT_USERNAME, ESP_MQTT_USERNAME and ESP_NODE_MQTT_USERNAME in .env must be three different accounts"
done
if grep -qE '^[[:space:]]*acl_file' "$conf"; then
  echo "ESP nodes: mosquitto.conf has an acl_file of its own; give $ESP_MQTT_USERNAME and $ESP_NODE_MQTT_USERNAME their topics there (docs/install.md)" >&2
fi

[ -f "$passwd" ] || : > "$passwd"
mosquitto_passwd -b "$passwd" "$ESP_MQTT_USERNAME" "$ESP_MQTT_PASSWORD"
mosquitto_passwd -b "$passwd" "$ESP_NODE_MQTT_USERNAME" "$ESP_NODE_MQTT_PASSWORD"

{
  echo "# written at every start by esp/broker-accounts.sh; a change made here is lost"
  { echo "$MQTT_USERNAME"; cut -d: -f1 "$passwd"; } | sort -u | while IFS= read -r user; do
    case $user in
      ""|"$ESP_MQTT_USERNAME"|"$ESP_NODE_MQTT_USERNAME") ;;
      *) printf 'user %s\ntopic readwrite #\ntopic read $SYS/#\n\n' "$user" ;;
    esac
  done
  printf 'user %s\ntopic readwrite mbg/nodes/#\n\n' "$ESP_MQTT_USERNAME"
  # a node says what it is and what it reads, and hears commands; it can never send one
  printf 'user %s\n' "$ESP_NODE_MQTT_USERNAME"
  for t in +/announce +/event +/status +/log +/+/+/state; do echo "topic write mbg/nodes/$t"; done
  for t in +/cmd +/+/+/command; do echo "topic read mbg/nodes/$t"; done
} > "$acl.new"
mv "$acl.new" "$acl"
chown 1883:1883 "$passwd" "$acl"

exec /docker-entrypoint.sh "$@"
