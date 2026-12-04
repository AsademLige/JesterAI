#!/bin/bash

COMPOSE="docker compose"
COMPOSE_FILES="-f docker-compose.yml -f docker-compose.dev.yml"

compose() {
    $COMPOSE $COMPOSE_FILES "$@"
}

if [ "$1" = "rebuild" ]; then
    echo "reload..."

    compose up -d --build --no-deps api bot

    echo
    echo "reload success"
    exit 0
fi

if [ "$1" = "stop" ] || [ "$1" = "down" ]; then
    echo "🛑 Остановка локального стенда..."
    compose down
    echo "✅ Остановлено."
    exit 0
fi

echo "🚀 Запуск локального стенда Jester TMA..."

compose down > /dev/null 2>&1

compose up -d --build --remove-orphans

echo
echo "⏳ Ожидание Tunnel..."

FRONTEND_URL=""
ENVSYNC_URL=""

for i in {1..60}; do

    if [ -z "$FRONTEND_URL" ] && [ -f "frontend_url.txt" ]; then
        FRONTEND_URL=$(cat frontend_url.txt | head -n 1)
    fi

    if [ -f "src/core/services/mini_app_gladiators/.env" ]; then
        ENVSYNC_URL=$(sed -n 's/^API_URL=//p' src/core/services/mini_app_gladiators/.env | head -n 1)
    fi

    if [ -n "$FRONTEND_URL" ] && [ "$ENVSYNC_URL" = "$FRONTEND_URL" ]; then
        break
    fi

    printf "."
    sleep 1
done

echo
echo "--------------------------------------------------"

if [ -n "$FRONTEND_URL" ]; then
    echo "✅ Mini app + API (один origin, CORS не нужен):"
    echo "   $FRONTEND_URL"
    echo
    echo "   API через тот же туннель: $FRONTEND_URL/api/gladiators"
    if [ "$ENVSYNC_URL" = "$FRONTEND_URL" ]; then
        echo "   .env гладиаторов синхронизирован: API_URL=$ENVSYNC_URL"
    else
        echo "   ⚠️ .env гладиаторов отстал: API_URL=${ENVSYNC_URL:-<пусто>} — ждёт env-sync"
    fi
    echo
    echo "   Не забыть обновить Web App URL в @BotFather на $FRONTEND_URL"
else
    echo "❌ Frontend tunnel не найден"
fi

echo "--------------------------------------------------"
echo "Локально без туннеля: http://localhost:5175 (?debug=1 — бои на моках)"
echo "Выход: ./dev.sh stop"