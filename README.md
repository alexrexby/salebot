# SaleBot — ИИ-продажник для Telegram

Бот на базе Claude, который сам ведёт диалог в Telegram: точно отвечает по базе знаний,
закрывает продукты низкого чека на оплату (Prodamus), записывает на созвон (Google Calendar)
и передаёт диалог живому менеджеру, когда не может ответить точно или закрыть высокий чек.
Продукты, база знаний и все ключи настраиваются через веб-админку.

## Возможности

- **Диалог-продажник** (tool-calling) с системным промптом из БД. Провайдер ответов
  переключаемый: **polza.ai** (по умолчанию) или прямой Anthropic.
- **Оплата низкого чека** — генерация платёжной ссылки Prodamus + webhook подтверждения.
- **Запись на созвон** — свободные слоты и события с Google Meet через Google Calendar.
- **Передача человеку** — уведомление менеджеру в TG + строка лида в Google Sheets; бот замолкает.
- **Админка** (FastAPI + Jinja) — продукты, база знаний, креды, диалоги, лиды.
- Single-tenant сейчас; схема БД с `tenant_id` — задел под SaaS.

## Стек

Python 3.12 · aiogram 3 · FastAPI · SQLAlchemy 2 (async) + PostgreSQL · Anthropic SDK ·
Prodamus · Google Calendar / Sheets.

## Структура

```
app/
  main.py            # FastAPI: webhook'и бота/Prodamus + админка
  config.py          # настройки из .env
  db/                # модели, сессия, шифрование кредов (Fernet)
  bot/               # aiogram Bot/Dispatcher (webhook) + хендлеры
  ai/                # системный промпт, инструменты, цикл Claude
  integrations/      # prodamus, gcal, sheets, notify
  services/          # креды, диалоги, оплаты
  admin/             # роуты + Jinja-шаблоны
  webhooks/          # telegram, prodamus
tests/               # pytest
```

## Быстрый старт (Docker)

1. Скопируйте окружение и заполните секреты приложения:
   ```bash
   cp .env.example .env
   ```
   Сгенерируйте `FERNET_KEY`:
   ```bash
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Задайте `ADMIN_LOGIN`, `ADMIN_PASSWORD`, `SESSION_SECRET` и `WEBHOOK_BASE_URL`
   (публичный HTTPS, в dev — адрес ngrok).

2. Поднимите сервис:
   ```bash
   docker compose up --build
   ```
   При старте создаются таблицы и тенант по умолчанию.

3. Откройте админку `http://localhost:8000/admin`, войдите и на вкладке **Креды** задайте:
   - `BOT_TOKEN` (от @BotFather), `ANTHROPIC_API_KEY`;
   - `PRODAMUS_SHOP`, `PRODAMUS_SECRET`;
   - `GCAL_SERVICE_ACCOUNT_JSON`, `GCAL_CALENDAR_ID`;
   - `SHEETS_SERVICE_ACCOUNT_JSON`, `SHEETS_SPREADSHEET_ID`;
   - `MANAGER_CHAT_ID`.

   > После первой установки `BOT_TOKEN` перезапустите сервис (`docker compose restart app`) —
   > бот инициализируется и зарегистрирует webhook на `WEBHOOK_BASE_URL/webhook/telegram`.

4. Заполните **Продукты** (отметьте «низкий чек» для тех, что бот закрывает сам) и **Базу знаний**.

### Локальный публичный адрес (dev)

```bash
ngrok http 8000
```
Подставьте выданный HTTPS-адрес в `WEBHOOK_BASE_URL` и перезапустите app.
Тот же базовый URL используется для `urlNotification` Prodamus — впишите
`<WEBHOOK_BASE_URL>/webhook/prodamus` в ЛК Prodamus → Настройка уведомлений.

## Запуск без Docker

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# поднимите Postgres и укажите DATABASE_URL в .env (host=localhost)
uvicorn app.main:app --reload --port 8000
```

## Тесты

```bash
pip install -r requirements.txt
pytest
```
Покрыты: подпись/верификация Prodamus и парсинг webhook-формы.

## Логика передачи человеку

Бот вызывает `escalate_to_human`, когда нет точного ответа в базе знаний, вопрос сложный
или нужно закрыть высокий чек. Диалог переходит в статус `escalated`, бот замолкает,
менеджер получает уведомление и ведёт клиента сам. Вернуть диалог боту можно в админке
(**Диалоги → Открыть → Вернуть боту**).

## Провайдер ответов (LLM)

Ответы генерирует переключаемый провайдер — по умолчанию **polza.ai** (OpenAI-совместимый
шлюз с доступом к Claude/GPT/Gemini и др.), с фолбэком на прямой Anthropic.

Управление через `.env`:
- `LLM_PROVIDER` — `polza` (по умолчанию) или `anthropic`.
- `POLZA_BASE_URL` — `https://polza.ai/api/v1`.
- `POLZA_MODEL` — id модели в формате `provider/model`, напр. `anthropic/claude-sonnet-4.5`
  (список: `https://polza.ai/models`).

Ключ задаётся в админке (**Креды → POLZA_API_KEY**) или через env. Берётся на
`https://polza.ai/dashboard/api-keys`. Tool calling (оплата, запись, эскалация) работает
в нативном OpenAI-формате — те же инструменты, что и для Anthropic.

Логика выбора: если `LLM_PROVIDER=polza` и есть `POLZA_API_KEY` — используется polza.ai;
иначе фолбэк на Anthropic при наличии `ANTHROPIC_API_KEY`. Если нет ни одного ключа —
бот вежливо сообщает о недоступности и зовёт менеджера.

## Telegram Business (ответы в личных диалогах)

Бот поддерживает два режима одновременно:

- **Обычный** — клиент пишет напрямую `@вашему_боту`.
- **Telegram Business** — бот подключается к **личному** аккаунту владельца и ведёт
  переписку в его личных диалогах от его имени.

Подключение (нужен **Telegram Premium** у владельца):
Настройки Telegram → «Telegram для бизнеса» → «Чат-боты» → указать вашего бота.
После этого Telegram присылает апдейты `business_connection` и `business_message`,
а бот отвечает с `business_connection_id`.

Поведение:
- По умолчанию бот отвечает в бизнес-диалогах **всегда**.
- Как только **владелец сам пишет** в диалог — этот диалог автоматически переходит в
  статус «передан человеку», и бот в нём замолкает (вернуть боту — в админке).
- Если в подключении выключено право отвечать (`can_reply`) или подключение отключено —
  бот молчит.

Подтверждение оплаты, выдача доступа и кнопки корректно отправляются с
`business_connection_id`, если диалог пришёл через бизнес-подключение.

## Настройка Google (service account)

1. Создайте service account в Google Cloud, включите Calendar API и Sheets API.
2. Скачайте JSON-ключ — его целиком вставьте в `GCAL_SERVICE_ACCOUNT_JSON` / `SHEETS_SERVICE_ACCOUNT_JSON`.
3. Дайте service account доступ: к нужному календарю (share) и к таблице (share по email service account).
4. Укажите `GCAL_CALENDAR_ID` (напр. email календаря) и `SHEETS_SPREADSHEET_ID` (из URL таблицы).

## Заметки по эволюции

- Схема создаётся через `create_all` при старте (MVP). Для прод-изменений схемы подключите Alembic.
- Менеджер на MVP отвечает клиенту со своего аккаунта; relay-ответы через бота — следующий шаг.
- База знаний идёт в промпт целиком; при росте — добавить RAG (векторный поиск).
