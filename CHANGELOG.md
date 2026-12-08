## [v1.4.0-testnet] - 2026-12-08
### Added
- **Автономная система тревоги Оракула (`oracle/alarm.py`, `oracle/general_quarters_alarm.wav`):** при ончейн-инициативе экстренной паузы моста (`PauseProposalSubmitted`) фоновый демон Оракула мгновенно запускает непрерывный бесшовный судовой сигнал боевой тревоги (*General Quarters*) и критическое системное уведомление ОС даже при закрытом браузере.
- **Ручное подтверждение оператором и настройки звука:** добавлен красный тревожный баннер в верхней части Пульта Оракула с кнопкой мгновенного отключения сигнала (**«🔕 Выключить тревогу»**), а также переключатель **«🔔 Звук тревоги: ВКЛ / ВЫКЛ»** (`ALARM_SOUND_ENABLED` в `oracle/config.env`) и кнопка проверки **«🔊 Тест сигнала»**.

### Changed
- **Архитектура интерфейса Панели Валидатора (`oracle/dashboard.html`):** кнопка и панель **«⚖ DAO-ГОЛОСОВАНИЯ И УПРАВЛЕНИЕ МОСТОМ»** перенесены внутрь нижней части **Панели Валидатора**, поскольку права выдвижения инициатив, вето и голосования за паузу принадлежат исключительно активным валидаторам.
- **Синхронное поведение вложенных шторок:** при закрытии секции DAO кнопка **Панели Валидатора** плавно подтягивается к верхней границе окна браузера; при закрытии **Панели Валидатора** вложенная панель DAO закрывается одновременно с ней.

## [v1.3.0-testnet] - 2026-12-07
### Архитектура ликвидности и управление
- **Конституционное ончейн-голосование валидаторов DAO (`BridgeStorageAndEvents.sol`, `PeoplesBridgePKOIN22.sol`):**
  - **Неизменяемые конституционные пороги:** **Кворум `55%`** активных нод для принятия решения (`DAO_QUORUM_BPS = 5500`) и **Вето `22%`** активных нод во время **7-дневного таймлока** (`DAO_VETO_BPS = 2200`, `DAO_TIMELOCK = 7 days`).
  - **Защита от случайного нажатия:** функции `revokeDaoVote` и `revokeDaoVeto` позволяют отозвать ошибочный голос до закрытия голосования; после набора `55%` приём голосов мгновенно закрывается (`Bridge: Quorum already reached`).
  - Валидаторы голосуют за изменение **комиссии моста при чеканке PKOIN22 в Optimism** (`0.00% – 5.00%`), пересмотр **пропорции распределения `80/20`** (`0% – 100%`), **архитектурные обновления моста** и общие решения сообщества.
- **Универсальное хранилище с алгоритмическим TWAP-ребалансом (`src/AutoRebalanceLiquidityVault.sol`):**
  - Единый публичный ребаланс диапазона (`autoRebalance`) по 30-минутной средневзвешенной цене Uniswap v3 (`TWAP`, `observe`), защищённый от flash-loan манипуляций и работающий автоматически без участия Квартета основателей Бастиона (далее Квартет) или администраторов.
  - **Два режима для LP (Liquidity Provider), то есть поставщиков ликвидности:** вечная блокировка без функции вывода (`lockForever = true`) для стартового пула Квартета (поддерживает внесение любыми частями в коридоре `>= 100x`) и свободный мгновенный вывод (`withdrawUserPosition`) для любых частных LP.
  - **Защищённая миграция хранилища (`30-day Timelock + Oracle Veto`):** перенос вечных позиций разрешён только напрямую в проверенный контракт-наследник (`supportsPermanentLock() == true`) после 30 дней публичного ожидания с правом вето кворума валидаторов Оракула (22%).
  - Добавлен полный набор автотестов Foundry (`test/AutoRebalanceLiquidityVault.t.sol`, все 9 тестов пройдены).
- **Кошелёк Моста (`frontend/index.html`):**
  - Добавлен прозрачный индикатор **«Вечный пул (TWAP Auto-Rebalance)»** с отображением статуса вечных позиций и полным адресом контракта хранилища.
  - Устранена двухэтапная задержка при открытии выпадающих панелей («⚠ Важно», список Z-шлюзов), обновлены оффлайн-пакет `pkoin22-wallet-offline.zip` и деплой на GitHub Pages.
- **Пульт Оракула (`oracle/dashboard.html`):**
  - Повышена отзывчивость кнопки запуска/остановки демона за счёт блокировки устаревших фоновых ответов опроса во время переключения статуса.

## [v1.2.4-testnet] - 2026-12-06
- **Единый интерактивный 3D-планетарий (`frontend/planetarium.js`):**
  - Реализована небесная сфера в экваториальных координатах с привязкой к Полярной звезде (`+90°`), Небесному экватору (`0°`) и Южному полюсу (`-90°`), включающая созвездия обоих полушарий (Большая и Малая Медведица, Кассиопея, Орион, Лебедь, Цефей, Южный Крест, Центавр, Сигма Октанта).
  - Уточнены эфемериды Луны и Солнца (NASA/Meeus): реалистичная ориентация лунного серпа на Солнце и расчёт реальных солнечных затмений без ложных срабатываний в обычные новолуния.
  - Добавлено управление в режиме «Только небо» (`Alt+H`): старт/пауза по клавише `Space`, панорамирование `+90°..-90°` с шагом `5°` (`↑`/`↓`), плавный зум (`0.45×–3.2×`) и стационарная панель управления.
- **3D-кнопки моста и единая пружинная физика окон (`frontend/index.html`, `oracle/dashboard.html`):**
  - Внедрены рельефные 3D-кнопки направлений (`Bastyon → Optimism` и `Optimism → Bastyon`) с векторными SVG-стрелками.
  - Унифицирован стандарт последовательного выдвижения, подтягивания к верхней границе экрана, зеркального обратного сворачивания и пружинного отскока (`blockBounce`) для окон кошелька, списка мультисиг-адресов и Панели валидатора в Оракуле.
- **Офлайн-сборка (`frontend/pkoin22-wallet-offline.zip`):**
  - Пересобран автономный архив кошелька `v1.2.4-testnet` с актуальными файлами интерфейса и планетария.

## [v1.2.3-testnet] - 2026-12-05
### Косметические и визуальные улучшения (UI & Астрономический фон)
- **Астрономический космический планетарий (`frontend/index.html`, `oracle/dashboard.html`):** добавлен интерактивный планетарий реального времени (`LST` и координаты наблюдателя через Geolocation / часовой пояс ПК) с каталогом узнаваемых созвездий (`RA / Dec`) и встроенной фотографией золотой Суперлуны, движущейся по орбите с точной текущей фазой и мягким пепельным терминатором.
- **Симметрия и тактильная 3D-полировка (`oracle/dashboard.html`, `frontend/index.html`):** выровнены габариты и высота верхней кнопки запуска Оракула (`168×32px`), соразмерные векторные иконки запуска/остановки, центрированный ряд кнопок управления, всплывающие подсказки `RU / EN` и зеркальный пружинный отскок карточек при открытии и сворачивании панелей.
- **Офлайн-сборка (`frontend/pkoin22-wallet-offline.zip`):** версия всех модулей и автономного архива кошелька синхронизирована до `v1.2.3-testnet`.

## [1.1.0-testnet] - 2026-11-26

## [v1.2.2-testnet] - 2026-12-03
### Улучшено (UI / UX и локализация)
- **Пульт Оракула (`oracle/dashboard.html`):**
  - Выровнены отступы вокруг панели управления и перенесена кнопка запуска/остановки Оракула в верхнюю строку статуса с фиксированной шириной элементов и крупной стрелкой `↔`.
  - Добавлена полная локализация (`RU / EN`) журнала демона Оракула и отчёта **Dry-Run тест**, а также крупные всплывающие подсказки для всех кнопок.
  - Оформлена чёрная 3D-кнопка **«Панель Валидатора»** с рельефным 3D-щитом в цветах Bastyon × Optimism и плавной фокусировкой при сворачивании.
- **Кошелёк Моста (`frontend/index.html`):**
  - Выровнен плавный 3D-градиент главных кнопок («Подключите ваш Wallet», «Конвертировать PKOIN в PKOIN22», «Конвертировать PKOIN22 в PKOIN»).
  - Длинное предупреждение об отправке без `OP_RETURN` убрано под выпадающую кнопку **«⚠ Важно ▾»**.
- **Безопасность (`ROADMAP.md`):** зафиксировано обязательное требование ротации всех тестовых EVM-ключей и `Z`-шлюзов перед запуском в OP Mainnet.

### Added & Changed (Architectural Split)
- **Standalone Oracle & Validator Desktop Dashboard:** Separated operator tools into `oracle/validator_dashboard.py` + `oracle/dashboard.html` with one-button daemon toggle, live Bastyon & OP Sepolia block telemetry, spring-animated Validator Panel, signed tranche monitor, and RU/EN localization.
- **Streamlined User Wallet UI:** Removed operator-only panels from `frontend/index.html` while keeping Bastyon Mini App SDK integration and custom branding.

## [1.0.2-testnet] - 2026-11-26
### Added & Improved
- **Bastyon Mini App Identity:** Added `frontend/b_manifest.json` and custom 512x512 layered icon `frontend/b_icon.png` with favicon and header integration.
- **Responsive Header Layout:** Restructured top header into a two-row grid.
- **Validator Panel Spring Physics:** Added 3D hinge spring reveal with auto-focus scroll and two-phase retraction with focus bounce.

# История версий (Changelog) — Народный Мост PKOIN22

## [1.0.1-testnet] - 2026-11-25
### Fixed & Improved
- **Wallet Selection & Sync:** Added explicit account selection (`wallet_requestPermissions`) on connect, auto-connect for active account (`eth_accounts`), and real-time `accountsChanged` / `chainChanged` synchronization in `frontend/index.html`.
- **Validator Log Localization:** Fixed dynamic RU/EN translation for the Validator Event Log (`renderValLog`) when toggling interface language.
- **Bastyon Mini App Payment:** Upgraded `sendViaBastyonSdk()` to use native `bastyonSdk.payment()` with automatic `504b3232...` recipient payload and amount input.

## [v1.0.0-testnet] — 2026-11-22
### Развёрнуто в сети OP Sepolia (Chain ID: 11155420)
* `PeoplesBridgePKOIN22` (`PKOIN22`): `0x456B0A1596874aE12e9a7DB93CF44BFE7403bf2b`
* `NoWithdrawLiquidityVault`: `0xB79fb2C2a44f7F09937Cb11D33741a269aD9375D`

### Основные возможности релиза
* **Консенсус и безопасность:** масштабируемый кворум 22% (от 22 до 55 нод), проверка Merkle Proof заголовков Bastyon (double SHA-256), No-Revert слэшинг недобросовестных нод, защита от повтора транзакций.
* **Экономика и награды:** распределение комиссии моста (0.30%) в пропорции 80% первым 22–55 подписавшим нодам (`claimNodeRewards`) и 20% в Казначейство; 100% компенсация газа в ETH (`claimGasCompensation`); льгота 0% комиссии на 365 дней для «Пионеров ликвидности» (`setLiquidityPioneers`).
* **Ликвидность:** вечный неизменяемый сейф `NoWithdrawLiquidityVault` для базовых пулов Uniswap V3 (`PKOIN22 / ETH 70%` и `PKOIN22 / DAI 30%`) с выводом только торговых комиссий.
* **Клиент и оракул:** полностью автономный веб-интерфейс (`frontend/index.html` без внешних CDN) с автоподключением кошелька, счётчиком активных нод и виджетами обоих пулов; пакет развёртывания ноды `pkoin22-oracle-node.tar.gz`.

## Planned for v1.0.0-mainnet (OP Mainnet Upgrade Checklist)
- **Economic Security:** Increase operator stake (`STAKE_AMOUNT`) from `0.01 ETH` to `0.02–0.05 ETH`.
- **7-Day Exit Cooldown (Challenge Period):** Lock operator stake for 7 days after `unregisterNode()` so the community and honest oracles can audit recent votes and execute slashing before withdrawal if malicious activity is detected.
- **Дата создания первого файла и инициализации репозитория:** `2026-11-22 02:09:28 +0400` (коммит `0235b9e`).
