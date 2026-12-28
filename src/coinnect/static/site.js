/* Shared by the home page and /sources: theme, language, small helpers. No third-party code. */
(function () {
  var root = document.documentElement;
  var T = {
    en: {
      first_access: 'First because we confirmed it accepts people in your country.',
      gemini_note: 'Price for Gemini’s advanced trading screen; the simple buy costs more.',
      rule_live: 'From now on, we only add live prices from companies with a publicly available API whose terms allow it, or don\'t clearly forbid it.',
      removed_h: 'No live prices: they don\'t allow it',
      removed_b: 'Their terms don\'t let us publish their live rates without permission. Where we show them, the number is our own estimate, not their price.',
      removed_terms: 'Terms',
      removed_gen: 'Our reading of their general terms',
      removed_line: 'Some exchanges don\'t allow their live rates to be published.',
      removed_see: 'See which',
      meta_title: 'Coinnect: the free open map for global money', meta_desc: 'Compare what arrives before you send money abroad. Free, no affiliate fees.',
      nav_compare: 'Compare', nav_sources: 'Sources', nav_method: 'Method', nav_api: 'API',
      h1: 'See <em>how much arrives</em> before you send money abroad',
      sub: 'Coinnect compares money transfer apps, banks and crypto routes. Free, no commissions from anyone, and every number says where it comes from.',
      corridor: 'Corridor', from: 'From', to: 'To', amount: 'Amount', swap: 'Swap currencies',
      find: 'Find a corridor', find_ph: 'Country or currency: mexico, nigeria, brl',
      snap: 'Market rate: the median of every fresh reference source, listed under the answer, including <a href="https://tassidicambio.bancaditalia.it/" rel="noopener">ECB &amp; Banca d\'Italia</a>. Quotes refresh every 5 minutes.',
      f_all: 'All', f_transfer: 'Apps and banks', f_crypto: 'Crypto and P2P', filter_label: 'Kind of route',
      to_word: 'to',
      lead_send: 'Send <strong>{amt} {from}</strong>.',
      lead_mid: ' The market rate would give <strong>{mid} {to}</strong>.',
      lead_best: ' Best listed route delivers <strong>{best} {to}</strong>',
      lead_tr: '; the best bank or app transfer delivers <strong>{tr} {to}</strong>',
      lead_vs: ' ({vs} vs market)',
      lead_nm: '. Official and parallel market rates differ here, so there is no single market rate to compare with',
      you_send: 'You send', they_receive: 'They receive', best_flag: 'Most arrives', ways_tr: 'Apps and banks, most arrives first', ways_cr: 'Crypto and P2P routes, most arrives first',
      cx_with: 'with {name}', cx_below: '{n} {to} less than the reference ({v})', cx_above: '{n} {to} more than the reference ({v}): see why below', cx_at: 'at the reference rate',
      vs_none_short: 'no single reference', steps_h: 'The route, step by step', via_src: 'price via {src}', confirm: 'Confirm the final amount with the provider before you send. Coinnect never touches your money.',
      prov_h: 'Where this number comes from', p_kind: 'Price', p_source: 'Source', p_rpw: 'World Bank Remittance Prices Worldwide', p_time: 'Usual time', p_limit: 'Limit', p_checked: 'Quoted at',
      lim_max: 'up to {n} {cur} per order on {via}',
      ab_h: 'Why more than the reference ({v})?', ab_p2p: 'The last step sells to people on {venue}, a peer-to-peer market where buyers pay a premium. It is a real offer, not free money:', ab_local: 'The last step sells digital dollars on {venue}, a local market where they trade above the reference. It is a real price, not free money:', ab_thin: 'A thin order book: the price holds only for small amounts. What it takes:',
      ab_accounts: 'An account with an identity check on each platform: {names}.', ab_limit: 'Order limits: {lim}.', ab_move: 'The price can move while your order fills; quotes refresh every 5 minutes.', ab_notc: 'Deposit, withdrawal and network fees are not counted here.',
      strip_h: 'Where each of the {n} ways lands', strip_ref: 'dashed line: reference {ref} {to}', strip_sr: '{n} ways to send, from {lo} to {hi} {to}; the reference gives {ref} {to}.',
      lead_tr2: ' Best app or bank: <strong>{tr} {to}</strong> with {name}.', lead_cr: ' Best crypto route: <strong>{cr} {to}</strong>.',
      cr_h: 'What a crypto route is', cr_what: 'You buy a digital dollar (USDT) with your money on an exchange, then sell it for the other currency, often to another person on a peer-to-peer (P2P) market.', cr_1: 'It can deliver more than a bank or an app.', cr_2: 'It needs an account with an identity check on each platform, a few steps, and it has per-order limits.', cr_3: 'Prices move, and network and withdrawal fees are not counted.', cr_who: 'For people who already use crypto. Coinnect only compares; it never holds or moves your money.',
      teaser: 'Crypto and P2P routes deliver up to {n} {to} today ({v} vs the reference).', teaser_btn: 'What it takes',
      ways_h: 'Ways to send', ref_h: 'Reference, not a way to send', ref_what: 'A reference is the official or mid-market rate. You cannot send money at it: it is the yardstick for judging how much each provider keeps. Each route shows how far it is from the market rate listed here.', ref_src: 'Source: {name}, {when}.', vs_ref: '{v} from the reference', vs_ref_above: '{v} from the reference, above it: check limits',
      vs_market: '{v} vs market', vs_above: '{v} vs market, above it: check limits', vs_none: 'no single market rate',
      above_note: ' Above the market rate usually means a peer-to-peer premium or a thin order book, with a size limit and a payment method to match.',
      s_live: 'Live price', s_estimate: 'Published fee', s_survey: 'Survey price', s_table: 'Live rate, fee table',
      n_live: 'Quotes from the sources, answered in the last refresh cycle',
      n_estimate: 'Fee from the provider’s published price list, checked by hand, on a daily reference rate; not a live quote',
      n_survey: 'World Bank price survey, not a live quote',
      n_table: 'The rate is live; the fee comes from a hand-kept table',
      fee_spread: 'fee and spread {v}%',
      min: 'min', hours: 'h', days: 'days',
      show_all: 'Show all {n} routes', show_less: 'Show fewer routes',
      loading: 'Loading rates', loading_sr: 'Loading rates',
      err_title: 'Rates are not answering right now', err_body: 'Nothing is wrong with your connection or your input. Try again in a minute.',
      err_429: 'Too many searches in a short time', err_429_body: 'Wait a minute and try again. A free API key raises the limit.',
      err_503: 'Rates are loading after a restart', err_503_body: 'This takes about 30 seconds. Try again then.',
      err_offline: 'You are offline', err_offline_body: 'Rates need a connection. They will load when you are back.',
      err_429h: 'This network has used its searches for this hour', err_429h_body: 'They come back at {time}. A free API key lifts the limit.',
      err_429d: 'This network has used its searches for today', err_429d_body: 'They come back tomorrow at {time}. A free API key lifts the limit.',
      cached_note: 'Searches from your network are used up for now. Showing the answer from {time} ({age}); it comes back at {back}.',
      cached_other: 'No search left for {amt} {from}: showing the answer for {camt} {from} from {time}.',
      retry: 'Try again',
      empty_title: 'No route found yet for {from} to {to}', empty_body: 'Coinnect does not cover this pair yet. These pairs have routes:',
      same_cur: 'Pick two different currencies.',
      kind_app: 'App or bank', kind_cr: 'Crypto', acc_row: 'Check that each platform accepts customers in your country.', pc_ok: 'Price is right', pc_diff: 'I got a different price', pc_anon: 'Anonymous. A person reviews it before it changes any estimate.', pc_got: 'What arrived', pc_sent: 'What you sent', pc_fee: 'Fee on top (optional)', pc_note: 'Note (optional)', pc_send: 'Send report', pc_cancel: 'Cancel', pc_thanks: 'Thank you. Your report is saved.', pc_err: 'It was not saved. Try again.', pc_lim: 'Too many reports from your connection. Try again in an hour.', pc_bad: 'Check the numbers: they must be more than zero.', pc_far: 'That is more than 10 times away from the price shown. Check the numbers.',
      map_h: 'Your money’s GPS', map_sub: '{n} known ways from {from} to {to}. Tap a line to choose it.', map_aria: 'Route map from {from} to {to}. Use the arrow keys to change route.', map_fast: 'Fastest', map_fewer: 'Fewer steps', hop_1: '1 step', hop_n: '{n} steps', map_fees: 'before some fees', miss: 'Not counted in this figure: {list}.', fee_dep: 'bank deposit fee', fee_wd: 'bank withdrawal fee', fee_net: 'network fee', fee_trade: 'trading fee', acc_note: 'Check that {venue} accepts customers in your country.', q_for: 'Indicative price: it was asked for {n} {cur}.', s_indic: 'Indicative', time_note: 'The minutes do not include your bank’s deposit or withdrawal, which can take days.', map_prev: 'Previous route', map_next: 'Next route', map_cloud: 'Digital money: no country', map_none: 'No route to draw from {from} to {to} yet.', map_off: '{code} is not on the map yet, so the route is drawn as a diagram.',
      bad_amount: 'Enter an amount above zero.',
      method_h: 'How we calculate',
      method_p1: '<strong>They receive</strong> is what you send, converted step by step, minus the trading fee and the spread (the gap between buy and sell price) at each step. <strong>Vs market</strong> compares it with the market rate alone.',
      method_p2: 'A route above the market rate is not free money. It is a peer-to-peer premium or a thin order book, with a size limit and a payment method to match. We mark those rows in amber.',
      mk_agree: 'Market rate {rate} {to} per {from}: median of {n} sources, within {sp}% of each other',
      mk_differ: 'Market rate {rate} {to} per {from}: median of {n} sources, which differ by {sp}%',
      mk_conflict: 'The {n} sources disagree by {sp}%: no single market rate to compare with',
      mk_parallel: 'Official and parallel rates differ here: no single market rate. Sources we read:',
      mk_one: 'Market rate {rate} {to} per {from}: one source', mk_official: 'official', mk_official_src: 'Official rate · {name}', mk_official_line: 'Official rate, {name}: {rate} {to} per {from}. A published reference, not a place where you can exchange money.', dex_note: 'DEX: an on-chain swap in your own wallet. You pay network gas. The price is a quote, not a firm offer, and Coinnect never executes a trade.', noexec_title: 'No venue we track can carry {from} to {to} today', noexec_body: 'We only list routes a person can actually do. The reference rate is shown below so you can compare any quote you get elsewhere.', mk_ago_min: '{m} min ago', mk_ago_h: '{h} h ago', mk_ago_now: 'just now',
      mk_rule: 'Rule: the median of the fresh sources (market feeds within 2 hours, central banks within 72 hours). The official rate is shown apart. Above 3% apart we show the band, not a rate.',
      method_p3: '<strong>Market rate</strong> is the median of every fresh reference source (central banks, the ECB, rate aggregators). One wrong feed cannot move it. When sources differ by more than 3% we show the band instead of one rate.',
      credits: 'Credits: central-bank rates come from each bank\u2019s own public service (Bank of Canada Valet, Banco de M\u00e9xico through Frankfurter, and others). Remittance prices include the World Bank Remittance Prices Worldwide survey (CC BY 4.0). Reference rates include European Central Bank, Banca d\'Italia (tassidicambio.bancaditalia.it), FloatRates, fawazahmed0/exchange-api.',
      counted_h: 'What is counted', counted_1: 'Trading fee and spread at every exchange step.', counted_2: 'The fee a transfer service publishes, on a daily reference rate. It is an estimate, not a live quote.', counted_3: 'Time: the sum of the usual time of each step.',
      notc_h: 'What is not counted', notc_1: 'Deposit and withdrawal fees, and network fees on chain.', notc_2: 'Peer-to-peer ad limits, payment method fit, and identity checks.', notc_3: 'Taxes, and your bank’s own charges for receiving money.',
      kinds: '<strong>Three kinds of price.</strong> <em>Live</em>: a source answered in the last cycle. <em>Estimate</em>: a fee from the provider’s price page, checked by hand, on a daily reference rate. <em>Survey</em>: the World Bank’s price survey. Only Live is a quote.',
      src_h: 'Where the numbers come from',
      f_live: 'Live sources answering', f_est: 'Estimates from published prices', f_last: 'Last full refresh', f_int: 'Refresh interval', f_int_v: 'every 5 minutes',
      of: '{a} of {b}', providers: '{n} providers', src_all: 'Every source with its state', sources_n: '{n} sources', source_1: '1 source',
      notanswer_h: 'Not answering yet.', notanswer_b: '{names}.',
      api_h: 'For people and for machines',
      api_p1: 'The same comparison is a free API and an agent tool. Rate history is open data, CC BY 4.0.',
      api_docs: 'API documentation', key_btn: 'Get a free API key', key_note: 'Shown once. Keep it somewhere safe.', key_copy: 'Copy', key_err: 'Could not create a key right now. Try again in a minute.',
      support: 'Support the project', support_note: 'Coinnect takes no commission. Donations in crypto keep it running.', copy: 'Copy', copied: 'Copied',
      foot_about: 'About', foot_privacy: 'Privacy', foot_api: 'API', foot_code: 'Source code', foot_sources: 'Sources', foot_wp: 'Whitepaper', foot_report: 'Report a problem',
      foot_line: 'Coinnect takes no commission from any provider. Built by KOA Labs. Rates are for comparison only; confirm with the provider before you send.',
      theme_dark: 'Dark', theme_light: 'Light', theme_aria: 'Switch between dark and light', lang_aria: 'Language',
      back: 'Back',
      s_title: 'Every source we compare, with its state',
      s_h1: 'Every source, and its state',
      s_intro: '{live} live sources and {est} estimate providers. Last full refresh {last}. A source that never answers is shown here as not answering, not left out.',
      g_ex: 'Exchanges and brokers', g_p2p: 'Peer-to-peer and local markets', g_cb: 'Central banks (reference only)', g_wise: 'Money transfer: live rate', g_est: 'Money transfer: published prices', g_other: 'Other reference sources',
      p_live: 'Live', p_est: 'Estimate', p_fee: 'Fee table', p_stale: 'Not answering',
      d_live: '{n} prices, refreshed with the last cycle', d_daily: '{n} prices, last read {m} min ago', d_est: 'Published fee, checked 2026-Q1', d_fee: 'Live rate, fee from a hand-kept table', d_stale: 'No fresh answer',
      d_ar: 'one price each, refreshed with the last cycle', ar_group: 'Argentina dollar markets ({n} venues through one feed)',
      loading_sources: 'Loading sources', src_err: 'The source list is not available right now. Try again in a minute.'
    },
    es: {
      first_access: 'Va primero porque confirmamos que acepta personas de tu país.',
      gemini_note: 'Precio de la pantalla de operación avanzada de Gemini; la compra simple cuesta más.',
      rule_live: 'A partir de ahora, solo agregamos precios en vivo de empresas con una API disponible al público cuyos términos lo permiten, o no lo prohíben claramente.',
      removed_h: 'Sin precios en vivo: no lo permiten',
      removed_b: 'Sus términos no nos dejan publicar sus precios en vivo sin permiso. Donde los mostramos, el número es nuestra propia estimación, no su precio.',
      removed_terms: 'Términos',
      removed_gen: 'Es nuestra lectura de sus términos generales',
      removed_line: 'Algunos exchanges no permiten que se publiquen sus precios en vivo.',
      removed_see: 'Ver cuáles',
      meta_title: 'Coinnect: el mapa abierto y gratuito del dinero global', meta_desc: 'Compara cuánto llega antes de mandar dinero a otro país. Gratis, sin comisiones de afiliados.',
      nav_compare: 'Comparar', nav_sources: 'Fuentes', nav_method: 'Método', nav_api: 'API',
      h1: 'Mira <em>cuánto llega</em> antes de mandar dinero a otro país',
      sub: 'Coinnect compara apps de envío de dinero, bancos y rutas cripto. Gratis, sin comisiones de nadie, y cada número dice de dónde sale.',
      corridor: 'Corredor', from: 'Desde', to: 'Hacia', amount: 'Monto', swap: 'Invertir monedas',
      find: 'Buscar un corredor', find_ph: 'País o moneda: méxico, nigeria, brl',
      snap: 'Tipo de mercado: la mediana de todas las fuentes de referencia recientes, listadas bajo la respuesta, incluida <a href="https://tassidicambio.bancaditalia.it/" rel="noopener">ECB &amp; Banca d\'Italia</a>. Las cotizaciones se actualizan cada 5 minutos.',
      f_all: 'Todas', f_transfer: 'Apps y bancos', f_crypto: 'Cripto y P2P', filter_label: 'Tipo de ruta',
      to_word: 'a',
      lead_send: 'Envía <strong>{amt} {from}</strong>.',
      lead_mid: ' Al tipo de cambio de mercado serían <strong>{mid} {to}</strong>.',
      lead_best: ' La mejor ruta listada entrega <strong>{best} {to}</strong>',
      lead_tr: '; la mejor transferencia por banco o app entrega <strong>{tr} {to}</strong>',
      lead_vs: ' ({vs} frente al mercado)',
      lead_nm: '. Aquí el tipo de cambio oficial y el paralelo son distintos, así que no hay un solo tipo de mercado con qué comparar',
      you_send: 'Tú envías', they_receive: 'Recibe', best_flag: 'Llega más', ways_tr: 'Apps y bancos, primero donde llega más', ways_cr: 'Rutas cripto y P2P, primero donde llega más',
      cx_with: 'con {name}', cx_below: '{n} {to} menos que la referencia ({v})', cx_above: '{n} {to} más que la referencia ({v}): mira por qué abajo', cx_at: 'al tipo de referencia',
      vs_none_short: 'sin referencia única', steps_h: 'La ruta, paso a paso', via_src: 'precio vía {src}', confirm: 'Confirma el monto final con el proveedor antes de enviar. Coinnect nunca toca tu dinero.',
      prov_h: 'De dónde sale este número', p_kind: 'Precio', p_source: 'Fuente', p_rpw: 'Banco Mundial, Remittance Prices Worldwide', p_time: 'Tiempo usual', p_limit: 'Límite', p_checked: 'Cotizado a las',
      lim_max: 'hasta {n} {cur} por orden en {via}',
      ab_h: '¿Por qué más que la referencia ({v})?', ab_p2p: 'El último paso vende a personas en {venue}, un mercado entre personas donde los compradores pagan una prima. Es una oferta real, no dinero gratis:', ab_local: 'El último paso vende dólares digitales en {venue}, un mercado local donde se cotizan por encima de la referencia. Es un precio real, no dinero gratis:', ab_thin: 'Un libro de órdenes delgado: el precio sólo aguanta montos chicos. Qué se necesita:',
      ab_accounts: 'Una cuenta con verificación de identidad en cada plataforma: {names}.', ab_limit: 'Límites por orden: {lim}.', ab_move: 'El precio puede moverse mientras se llena tu orden; las cotizaciones se actualizan cada 5 minutos.', ab_notc: 'Aquí no se cuentan comisiones de depósito, retiro ni de red.',
      strip_h: 'Dónde cae cada una de las {n} formas', strip_ref: 'línea punteada: referencia {ref} {to}', strip_sr: '{n} formas de enviar, de {lo} a {hi} {to}; la referencia da {ref} {to}.',
      lead_tr2: ' Mejor app o banco: <strong>{tr} {to}</strong> con {name}.', lead_cr: ' Mejor ruta cripto: <strong>{cr} {to}</strong>.',
      cr_h: 'Qué es una ruta cripto', cr_what: 'Compras un dólar digital (USDT) con tu dinero en un exchange y luego lo vendes por la otra moneda, muchas veces a otra persona en un mercado entre personas (P2P).', cr_1: 'Puede entregar más que un banco o una app.', cr_2: 'Necesita una cuenta con verificación de identidad en cada plataforma, varios pasos, y tiene límites por orden.', cr_3: 'Los precios se mueven, y no se cuentan comisiones de red ni de retiro.', cr_who: 'Para quien ya usa cripto. Coinnect sólo compara; nunca guarda ni mueve tu dinero.',
      teaser: 'Las rutas cripto y P2P entregan hasta {n} {to} hoy ({v} frente a la referencia).', teaser_btn: 'Qué se necesita',
      ways_h: 'Formas de enviar', ref_h: 'Referencia, no una forma de enviar', ref_what: 'Una referencia es el tipo oficial o de mercado. No se puede enviar dinero a ese tipo: sirve de vara para juzgar cuánto se queda cada proveedor. Cada ruta muestra qué tan lejos está del tipo de mercado de este bloque.', ref_src: 'Fuente: {name}, {when}.', vs_ref: '{v} de la referencia', vs_ref_above: '{v} de la referencia, por encima: revisa límites',
      vs_market: '{v} frente al mercado', vs_above: '{v} frente al mercado, por encima: revisa límites', vs_none: 'sin un solo tipo de mercado',
      above_note: ' Estar por encima del tipo de mercado suele ser una prima entre personas o un libro de órdenes delgado, con límite de monto y un método de pago a juego.',
      s_live: 'Precio en vivo', s_estimate: 'Comisión publicada', s_survey: 'Precio de encuesta', s_table: 'Tipo en vivo, tabla de comisión',
      n_live: 'Cotizaciones de las fuentes, respondidas en el último ciclo',
      n_estimate: 'Comisión de la lista de precios publicada del proveedor, revisada a mano, sobre un tipo de referencia diario; no es una cotización en vivo',
      n_survey: 'Encuesta de precios del Banco Mundial, no es una cotización en vivo',
      n_table: 'El tipo de cambio es en vivo; la comisión sale de una tabla hecha a mano',
      fee_spread: 'comisión y diferencial {v}%',
      min: 'min', hours: 'h', days: 'días',
      show_all: 'Ver las {n} rutas', show_less: 'Ver menos rutas',
      loading: 'Cargando tasas', loading_sr: 'Cargando tasas',
      err_title: 'Las tasas no responden por ahora', err_body: 'No es tu conexión ni lo que escribiste. Intenta de nuevo en un minuto.',
      err_429: 'Demasiadas búsquedas en poco tiempo', err_429_body: 'Espera un minuto e intenta de nuevo. Una llave de API gratis sube el límite.',
      err_503: 'Las tasas se están cargando tras un reinicio', err_503_body: 'Tarda unos 30 segundos. Intenta de nuevo entonces.',
      err_offline: 'Estás sin conexión', err_offline_body: 'Las tasas necesitan conexión. Cargarán cuando vuelvas.',
      err_429h: 'Esta red ya usó sus búsquedas de esta hora', err_429h_body: 'Vuelven a las {time}. Una llave de API gratis quita el límite.',
      err_429d: 'Esta red ya usó sus búsquedas de hoy', err_429d_body: 'Vuelven mañana a las {time}. Una llave de API gratis quita el límite.',
      cached_note: 'Las búsquedas de tu red están agotadas por ahora. Mostramos la respuesta de las {time} ({age}); vuelven a las {back}.',
      cached_other: 'No quedan búsquedas para {amt} {from}: mostramos la respuesta para {camt} {from} de las {time}.',
      retry: 'Intentar de nuevo',
      empty_title: 'Aún no hay ruta de {from} a {to}', empty_body: 'Coinnect todavía no cubre este par. Estos pares sí tienen rutas:',
      same_cur: 'Elige dos monedas distintas.',
      kind_app: 'App o banco', kind_cr: 'Cripto', acc_row: 'Revisa que cada plataforma acepte clientes de tu país.', pc_ok: 'El precio es correcto', pc_diff: 'Me dieron otro precio', pc_anon: 'Es anónimo. Una persona lo revisa antes de que cambie cualquier estimación.', pc_got: 'Lo que llegó', pc_sent: 'Lo que enviaste', pc_fee: 'Comisión aparte (opcional)', pc_note: 'Nota (opcional)', pc_send: 'Enviar reporte', pc_cancel: 'Cancelar', pc_thanks: 'Gracias. Tu reporte quedó guardado.', pc_err: 'No se guardó. Inténtalo de nuevo.', pc_lim: 'Demasiados reportes desde tu conexión. Inténtalo en una hora.', pc_bad: 'Revisa los números: deben ser mayores que cero.', pc_far: 'Está a más de 10 veces del precio mostrado. Revisa los números.',
      map_h: 'El GPS de tu dinero', map_sub: '{n} caminos conocidos de {from} a {to}. Toca una línea para elegirla.', map_aria: 'Mapa de rutas de {from} a {to}. Usa las flechas del teclado para cambiar de ruta.', map_fast: 'Más rápida', map_fewer: 'Menos pasos', hop_1: '1 paso', hop_n: '{n} pasos', map_fees: 'antes de algunas comisiones', miss: 'No se cuenta en esta cifra: {list}.', fee_dep: 'comisión por depósito bancario', fee_wd: 'comisión por retiro bancario', fee_net: 'comisión de red', fee_trade: 'comisión de compraventa', acc_note: 'Revisa que {venue} acepte clientes en tu país.', q_for: 'Precio indicativo: se consultó para {n} {cur}.', s_indic: 'Indicativo', time_note: 'Los minutos no incluyen el depósito ni el retiro en tu banco, que pueden tardar días.', map_prev: 'Ruta anterior', map_next: 'Ruta siguiente', map_cloud: 'Dinero digital: sin país', map_none: 'Aún no hay ruta que dibujar de {from} a {to}.', map_off: '{code} todavía no está en el mapa; la ruta va como diagrama.',
      bad_amount: 'Escribe un monto mayor que cero.',
      method_h: 'Cómo calculamos',
      method_p1: '<strong>Recibe</strong> es lo que envías, convertido paso a paso, menos la comisión de compra-venta y el diferencial (la distancia entre precio de compra y de venta) en cada paso. <strong>Frente al mercado</strong> lo compara con el tipo de cambio de mercado solo.',
      method_p2: 'Una ruta por encima del tipo de mercado no es dinero gratis. Es una prima entre personas o un libro de órdenes delgado, con límite de monto y un método de pago a juego. Esas filas van en ámbar.',
      mk_agree: 'Tipo de mercado {rate} {to} por {from}: mediana de {n} fuentes, a menos de {sp}% entre sí',
      mk_differ: 'Tipo de mercado {rate} {to} por {from}: mediana de {n} fuentes, que difieren {sp}%',
      mk_conflict: 'Las {n} fuentes discrepan {sp}%: no hay un solo tipo de mercado con qué comparar',
      mk_parallel: 'Aquí el tipo oficial y el paralelo difieren: no hay un solo tipo de mercado. Fuentes que leemos:',
      mk_one: 'Tipo de mercado {rate} {to} por {from}: una fuente', mk_official: 'oficial', mk_official_src: 'Tipo de cambio oficial · {name}', mk_official_line: 'Tipo de cambio oficial, {name}: {rate} {to} por {from}. Es una referencia publicada, no un lugar donde puedas cambiar dinero.', dex_note: 'DEX: un cambio en la cadena, desde tu propia billetera. Pagas la comisión de red (gas). El precio es una cotización, no una oferta en firme, y Coinnect nunca ejecuta una operación.', noexec_title: 'Hoy ningún sitio que seguimos puede llevar {from} a {to}', noexec_body: 'Sólo mostramos rutas que una persona puede hacer de verdad. Abajo va el tipo de referencia para que compares cualquier cotización que te den en otro lado.', mk_ago_min: 'hace {m} min', mk_ago_h: 'hace {h} h', mk_ago_now: 'ahora mismo',
      mk_rule: 'Regla: la mediana de las fuentes recientes (feeds de mercado de las últimas 2 horas, bancos centrales de las últimas 72). El tipo oficial se muestra aparte. Con más de 3% de diferencia mostramos la banda, no un tipo.',
      method_p3: '<strong>Tipo de mercado</strong> es la mediana de todas las fuentes de referencia recientes (bancos centrales, el BCE, agregadores). Un feed equivocado no lo mueve. Si las fuentes difieren más de 3% mostramos la banda en vez de un solo tipo.',
      credits: 'Cr\u00e9ditos: las tasas de bancos centrales vienen del servicio p\u00fablico de cada banco (Bank of Canada Valet, Banco de M\u00e9xico a trav\u00e9s de Frankfurter y otros). Los precios de remesas incluyen la encuesta Remittance Prices Worldwide del Banco Mundial (CC BY 4.0). Las tasas de referencia incluyen European Central Bank, Banca d\'Italia (tassidicambio.bancaditalia.it), FloatRates, fawazahmed0/exchange-api.',
      counted_h: 'Qué se cuenta', counted_1: 'Comisión y diferencial en cada paso por exchange.', counted_2: 'La comisión que publica el servicio de transferencia, sobre un tipo de referencia diario. Es una estimación, no una cotización en vivo.', counted_3: 'Tiempo: la suma del tiempo habitual de cada paso.',
      notc_h: 'Qué no se cuenta', notc_1: 'Comisiones de depósito y retiro, y comisiones de red en cadena.', notc_2: 'Límites de anuncios entre personas, método de pago e identidad.', notc_3: 'Impuestos y los cargos de tu banco por recibir dinero.',
      kinds: '<strong>Tres tipos de precio.</strong> <em>En vivo</em>: una fuente respondió en el último ciclo. <em>Estimación</em>: una comisión de la página de precios del proveedor, revisada a mano, sobre un tipo de referencia diario. <em>Encuesta</em>: la encuesta de precios del Banco Mundial. Solo En vivo es una cotización.',
      src_h: 'De dónde salen los números',
      f_live: 'Fuentes en vivo que responden', f_est: 'Estimaciones de precios publicados', f_last: 'Última actualización completa', f_int: 'Intervalo de actualización', f_int_v: 'cada 5 minutos',
      of: '{a} de {b}', providers: '{n} proveedores', src_all: 'Todas las fuentes con su estado', sources_n: '{n} fuentes', source_1: '1 fuente',
      notanswer_h: 'Sin responder aún.', notanswer_b: '{names}.',
      api_h: 'Para personas y para máquinas',
      api_p1: 'La misma comparación es una API gratis y una herramienta para agentes. El historial de tasas es dato abierto, CC BY 4.0.',
      api_docs: 'Documentación de la API', key_btn: 'Obtener una llave de API gratis', key_note: 'Se muestra una sola vez. Guárdala en un lugar seguro.', key_copy: 'Copiar', key_err: 'No se pudo crear la llave ahora. Intenta en un minuto.',
      support: 'Apoyar el proyecto', support_note: 'Coinnect no cobra comisión. Las donaciones en cripto lo mantienen en marcha.', copy: 'Copiar', copied: 'Copiado',
      foot_about: 'Acerca de', foot_privacy: 'Privacidad', foot_api: 'API', foot_code: 'Código fuente', foot_sources: 'Fuentes', foot_wp: 'Whitepaper', foot_report: 'Reportar un problema',
      foot_line: 'Coinnect no recibe comisión de ningún proveedor. Hecho por KOA Labs. Las tasas son solo para comparar; confirma con el proveedor antes de enviar.',
      theme_dark: 'Oscuro', theme_light: 'Claro', theme_aria: 'Cambiar entre oscuro y claro', lang_aria: 'Idioma',
      back: 'Volver',
      s_title: 'Todas las fuentes que comparamos, con su estado',
      s_h1: 'Cada fuente y su estado',
      s_intro: '{live} fuentes en vivo y {est} proveedores con estimación. Última actualización completa {last}. Una fuente que nunca responde aparece aquí como sin responder, no se esconde.',
      g_ex: 'Exchanges y casas de cambio', g_p2p: 'Mercados entre personas y locales', g_cb: 'Bancos centrales (solo referencia)', g_wise: 'Transferencia de dinero: tipo de cambio en vivo', g_est: 'Transferencia de dinero: precios publicados', g_other: 'Otras fuentes de referencia',
      p_live: 'En vivo', p_est: 'Estimación', p_fee: 'Tabla de comisiones', p_stale: 'Sin responder',
      d_live: '{n} precios, actualizados en el último ciclo', d_daily: '{n} precios, última lectura hace {m} min', d_est: 'Comisión publicada, revisada 2026-T1', d_fee: 'Tasa en vivo, comisión de una tabla mantenida a mano', d_stale: 'Sin respuesta reciente',
      d_ar: 'un precio cada uno, actualizado en el último ciclo', ar_group: 'Mercados del dólar en Argentina ({n} sitios en una sola fuente)',
      loading_sources: 'Cargando fuentes', src_err: 'La lista de fuentes no está disponible ahora. Intenta en un minuto.'
    }
  };
  // The 17 languages the site speaks. en and es are inline above; the others load on demand from
  // /static/i18n/site/<code>.js (machine translations, marked for native review in each file).
  var LANGS = [['en', 'English'], ['es', 'Español'], ['pt', 'Português'], ['fr', 'Français'], ['ar', 'العربية'], ['hi', 'हिन्दी'],
    ['bn', 'বাংলা'], ['id', 'Bahasa Indonesia'], ['ja', '日本語'], ['de', 'Deutsch'], ['tl', 'Filipino'], ['vi', 'Tiếng Việt'],
    ['th', 'ไทย'], ['sw', 'Kiswahili'], ['ur', 'اردو'], ['zh-CN', '简体中文'], ['zh-TW', '繁體中文']];
  var CODES = LANGS.map(function (l) { return l[0]; });
  var RTL = { ar: 1, ur: 1 };
  var LOCALE = { 'es': 'es-MX', 'pt': 'pt-BR' };
  var SITE_V = '2026.12.28.6';
  function pick(code) {
    if (!code) return null; code = String(code);
    if (CODES.indexOf(code) >= 0) return code;
    var low = code.toLowerCase();
    for (var i = 0; i < CODES.length; i++) if (CODES[i].toLowerCase() === low) return CODES[i];
    if (low === 'zh-hk' || low === 'zh-mo' || low === 'zh-hant') return 'zh-TW';
    if (low.indexOf('zh') === 0) return 'zh-CN';
    if (low === 'fil') return 'tl';
    var base = low.split('-')[0];
    return CODES.indexOf(base) >= 0 ? base : null;
  }
  var lang = 'en';
  try {
    var qs = new URLSearchParams(location.search).get('lang'), sv = localStorage.getItem('coinnect_lang');
    lang = pick(qs) || pick(sv) || pick(navigator.language) || 'en';
  } catch (e) {}
  function loadLang(l, done) {
    if (T[l] || l === 'en') return done();
    var sc = document.createElement('script');
    sc.src = '/static/i18n/site/' + l + '.js?v=' + SITE_V;
    sc.onload = function () { if (window.SiteLocales && window.SiteLocales[l]) T[l] = window.SiteLocales[l]; done(); };
    sc.onerror = function () { done(); };  // missing bundle: t() falls back to English, never to a raw key
    document.head.appendChild(sc);
  }
  function t(key, vars) {
    var s = (T[lang] && T[lang][key]) || T.en[key] || key;
    if (vars) s = s.replace(/\{(\w+)\}/g, function (m, k) { return vars[k] != null ? vars[k] : m; });
    return s;
  }
  function applyStatic() {
    root.lang = lang; root.dir = RTL[lang] ? 'rtl' : 'ltr';
    Array.prototype.forEach.call(document.querySelectorAll('[data-i]'), function (el) { el.textContent = t(el.getAttribute('data-i')); });
    Array.prototype.forEach.call(document.querySelectorAll('[data-ih]'), function (el) { el.innerHTML = t(el.getAttribute('data-ih')); });
    Array.prototype.forEach.call(document.querySelectorAll('[data-iph]'), function (el) { el.setAttribute('placeholder', t(el.getAttribute('data-iph'))); });
    Array.prototype.forEach.call(document.querySelectorAll('[data-ia]'), function (el) { el.setAttribute('aria-label', t(el.getAttribute('data-ia'))); });
    var lb = document.getElementById('lang');
    if (lb) {
      if (lb.options.length !== LANGS.length) { lb.innerHTML = ''; LANGS.forEach(function (l) { var o = document.createElement('option'); o.value = l[0]; o.textContent = l[1]; o.lang = l[0]; lb.appendChild(o); }); }
      lb.value = lang; lb.setAttribute('aria-label', t('lang_aria'));
    }
    var tb = document.getElementById('theme'); if (tb) { if (!tb.hasAttribute('data-icon')) tb.textContent = root.getAttribute('data-theme') === 'dark' ? t('theme_dark') : t('theme_light'); tb.setAttribute('aria-label', t('theme_aria')); tb.title = t('theme_aria'); }
  }
  var theme = null; try { theme = localStorage.getItem('koa-theme'); } catch (e) {}
  if (theme !== 'light' && theme !== 'dark') { try { theme = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'; } catch (e) { theme = 'light'; } }
  root.setAttribute('data-theme', theme);

  window.Site = {
    t: t, apply: applyStatic, get lang() { return lang; },
    onLang: [],
    langs: LANGS,
    setLang: function (l, noSave) {
      l = pick(l) || 'en'; var self = this;
      loadLang(l, function () {
        lang = l;
        if (!noSave) {
          try { localStorage.setItem('coinnect_lang', l); } catch (e) {}
          try { var u = new URL(location.href); u.searchParams.set('lang', l); history.replaceState(null, '', u.pathname + u.search + u.hash); } catch (e) {}  // the language is deep-linkable
        }
        applyStatic(); self.onLang.forEach(function (f) { f(); });
      });
    },
    toggleTheme: function () {
      var n = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
      root.setAttribute('data-theme', n); try { localStorage.setItem('koa-theme', n); } catch (e) {} applyStatic();
    },
    esc: function (x) { return String(x).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); },
    num: function (n, dec) { return Number(n).toLocaleString(LOCALE[lang] || lang, { minimumFractionDigits: dec || 0, maximumFractionDigits: dec || 0 }); },
    mins: function (m) { return m < 90 ? m + ' ' + t('min') : (m < 2880 ? Math.round(m / 60) + ' ' + t('hours') : Math.round(m / 1440) + ' ' + t('days')); }
  };
  document.addEventListener('DOMContentLoaded', function () {
    applyStatic();
    if (lang !== 'en' && !T[lang]) window.Site.setLang(lang, true);
    var lb = document.getElementById('lang'); if (lb) lb.addEventListener('change', function () { window.Site.setLang(lb.value); });
    var tb = document.getElementById('theme'); if (tb) tb.addEventListener('click', function () { window.Site.toggleTheme(); });
  });
})();
