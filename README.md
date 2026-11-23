# SnakeGPT для Battlesnake

Бот для Duels, Standard, Royale и Constrictor. Сервер работает на Python 3.9+
без сторонних зависимостей. Docker-образ использует Python 3.11.

## Локальный запуск

```sh
python3 server.py
curl -fsS http://127.0.0.1:8000/
python3 -m unittest discover -s tests -v
```

По умолчанию сервер слушает `0.0.0.0:8000`. Переменные `HOST` и `PORT`
переопределяют адрес и порт. Для локального матча запустите второго бота
на другом порту или укажите другой URL.

```sh
battlesnake play -g standard -m standard -W 11 -H 11 -s -t 500 -r 31415 \
  -n SnakeGPT -u http://127.0.0.1:8000 -n Opponent -u http://127.0.0.1:8001
```

## Матчи и замеры

Скачайте [официальный CLI v1.2.3](https://github.com/BattlesnakeOfficial/rules/releases/tag/v1.2.3).
Команда `smoke` проводит по одной игре в каждом режиме. Команда `tune`
сравнивает варианты весов в Duels с базовой стратегией и двумя простыми
соперниками. Каждая пара игр проводится на одном сиде со сменой сторон.
Сиды для выбора весов и контрольной серии различаются.

```sh
python3 -m tools.benchmark /path/to/battlesnake smoke
python3 -m tools.benchmark /path/to/battlesnake tune --pairs 4
```

Для замера на одном ядре запустите эти команды на Linux с флагом
`--one-core`. Скрипт закрепит сервер и игровой движок за одним доступным
логическим CPU. В отчёте выводятся максимальная задержка из реплеев CLI и
время обработки каждого HTTP-хода на сервере. Порог проверки — строго
менее 500 мс. Для сдачи используйте серию из 11 дуэлей против эталонов
курса. Побед должно быть больше, чем поражений.

## Бесплатный деплой

Запустите в [Northflank Sandbox](https://northflank.com/pricing) один
Combined Service из ветки `main` приватного GitHub-репозитория. Выберите
сборку из корневого Dockerfile и откройте публичный HTTP-порт 8000.
Northflank выдаст HTTPS-адрес. Проверьте `GET /`, `POST /move` на
[формате Arena](https://docs.battlesnake.com/api/example-move) и пробную
игру. Зарегистрируйте этот URL в [Arena](https://arena.battlesnake.com/)
и включите Duels. Подключите остальные режимы после пробных игр. Для
обновления продвигайте в `main` проверенные версии и сохраняйте URL бота.

## Результаты локального прогона 23 ноября

| Режим | Пробная игра против локальных стратегий | Макс. задержка CLI |
| --- | --- | --- |
| Duels | Победа | 109 мс |
| Standard | Победа | 150 мс |
| Royale | Победа | 160 мс |
| Constrictor | Победа | 139 мс |

В Duels базовая версия набрала 8 побед и 4 ничьи в контрольной серии.
Увеличение веса территории дало тот же результат и 4 ничьи в прямых
встречах с базовой версией. Увеличение веса длины дало 6 побед, 5 ничьих
и 1 поражение на сидах для подбора. Оставлены исходные веса. В серии из
2 911 запросов максимум обработки HTTP-хода составил 160,3 мс на macOS.
Замер с фиксацией одного ядра Linux и рейтинговые игры Arena ещё предстоят.

## PythonAnywhere Beginner

Бот доступен на [2emo2live.pythonanywhere.com](https://2emo2live.pythonanywhere.com).
Для повторного развёртывания соберите ZIP с файлами `server.py`, `wsgi.py` и
каталогом `battlesnake/`, сохранив структуру каталогов. Загрузите архив через
Files и распакуйте его в `~/snake_arena`. В разделе Web выберите Manual
configuration и Python 3.11. В файле конфигурации WSGI укажите:

```python
import sys
from functools import partial

sys.path.insert(0, "/home/2emo2live/snake_arena")
from wsgi import application as battlesnake_app

application = partial(battlesnake_app, max_budget=0.045)
```

Нажмите Reload и запустите Test в Arena. Бюджет поиска указан в секундах.
У аккаунта один веб-воркер, поэтому параллельные игры могут увеличивать
очередь запросов. Для размещения в США выбран игровой регион US-East.
