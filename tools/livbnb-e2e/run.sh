#!/usr/bin/env bash
# Essai de LivBNB Tracker sur l'émulateur Android (appelé par .github/workflows/livbnb-e2e.yml).
# Usage : bash tools/livbnb-e2e/run.sh <niveau d'API>
API="${1:-35}"
PKG=cd.bisondeboutique.livbnb
mkdir -p e2e-shots

# serveur BNB de démonstration, joignable par l'émulateur à l'adresse 10.0.2.2:8000
BNB_DEBUG=1 nohup python manage.py runserver 0.0.0.0:8000 --noreload > server.log 2>&1 &
for i in $(seq 1 30); do curl -fs http://127.0.0.1:8000/api/ping/ >/dev/null && break; sleep 1; done

adb wait-for-device
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb shell settings put system screen_off_timeout 1800000
adb shell svc power stayon true
adb shell input keyevent 82
# pas de fenêtres « … ne répond pas » de l'émulateur par-dessus les captures ; on laisse le lanceur finir de démarrer
adb shell settings put global hide_error_dialogs 1
adb shell settings put secure anr_show_background 0
sleep 25

# position de l'émulateur : Gombe (Kinshasa), avec de petits déplacements toutes les 5 secondes
if [ "$API" -ge 30 ]; then adb shell cmd location set-location-enabled true; else
  adb shell settings put secure location_providers_allowed +gps; adb shell settings put secure location_providers_allowed +network; fi
( i=0; while true; do i=$(( (i + 1) % 20 )); adb emu geo fix "15.31$(printf '%02d' $i)" "-4.32$(printf '%02d' $i)" >/dev/null 2>&1; sleep 5; done ) &
GEO=$!

# -g : autorisations accordées à l'installation (localisation, notifications)
adb install -r -g e2e/livbnb-e2e.apk
adb logcat -c

python tools/livbnb-e2e/drive.py "$API"
STATUS=$?

kill $GEO 2>/dev/null
pkill -f 'manage.py runserver' 2>/dev/null
cp server.log e2e-shots/server.log 2>/dev/null
exit $STATUS
