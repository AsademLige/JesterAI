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

if [ "$1" != "watch" ]; then
    echo "Запуск локального стенда Jester TMA..."

    compose down > /dev/null 2>&1 || exit $?
    : > frontend_url.txt
    compose up -d --build --remove-orphans || exit $?
fi

print_links() {
    local url="$1"
    echo
    echo "--------------------------------------------------"
    echo "telegram app's и API:"
    echo "   Гладиаторы: $url/gladiators/"
    echo "   Охота:      $url/hunting/"
    echo "   Рыбалка:    $url/fishing/"
    echo
    echo "   API гладиаторов: $url/api/gladiators"
    echo "   API охоты:       $url/api/battle"
    echo "   API рыбалки:     $url/api/fishing"
    echo
    echo "   В @BotFather обновите адреса мини-приложений дев-бота:"
    echo "   gladiators -> $url/gladiators/"
    echo "   hunting    -> $url/hunting/"
    echo "   fishing    -> $url/fishing/"
    echo "--------------------------------------------------"
}

echo "Локально:"
echo "   http://localhost:5175/gladiators/?debug=1"
echo "   http://localhost:5175/hunting/?debug=1"
echo "   http://localhost:5175/fishing/?debug=1"
echo "Ожидание адреса туннеля; при переподключении ссылки обновятся автоматически."
echo "Ctrl+C завершает только наблюдение; остановка стенда: ./dev.sh stop"
trap 'echo; echo "Наблюдение остановлено; контейнеры продолжают работать."; exit 0' INT
trap 'exit 0' TERM

last_url=""
while true; do
    current_url=""
    if [ -f "frontend_url.txt" ]; then
        while IFS= read -r line; do
            line=${line%$'\r'}
            if [[ "$line" =~ ^https://[a-zA-Z0-9.-]+\.free\.pinggy\.net$ ]]; then
                current_url="$line"
            fi
        done < frontend_url.txt
    fi

    if [ "$current_url" != "$last_url" ]; then
        if [ -n "$current_url" ]; then
            if [ -n "$last_url" ]; then
                echo "Адрес туннеля изменился; предыдущие ссылки больше не актуальны."
            fi
            print_links "$current_url"
        else
            echo "Туннель отключён; предыдущие ссылки больше не актуальны. Ожидание переподключения..."
        fi
        last_url="$current_url"
    fi

    sleep 1
done
