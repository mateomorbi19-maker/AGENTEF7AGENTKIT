# Agente F7 — versión en código (Agent Kit)

Proyecto creado el 15/11/2026 para reemplazar por código el agente de ventas de F7 hecho en n8n. La base es el Agent Kit 1.1 de Basdonax AI (Python, LangGraph, FastAPI). Español rioplatense en mensajes y documentación.

## Qué leer antes de tocar

1. Este archivo.
2. [AGENTS.md](AGENTS.md): cómo está hecho el kit (lo escribió su autor; sirve para entender el código).
3. [referencia-f7/LEEME.md](referencia-f7/LEEME.md): qué hace hoy F7 y dónde está cada fuente.
4. [docs/MAPA_MIGRACION.md](docs/MAPA_MIGRACION.md): qué hay que pasar de n8n al kit y en qué estado está.
5. [docs/INSTALAR_EN_EASYPANEL.md](docs/INSTALAR_EN_EASYPANEL.md): cómo se despliega en el servidor.

## Estado y plan

**El 20/11 Mateo aclaró que el agente de n8n no se usa más: todo el trabajo va sobre este agente en código.** Plan propuesto a Mateo el 15/11/2026; él pidió arrancar con la etapa 1. Cada etapa se le muestra terminada antes de pasar a la siguiente.

1. **Base — HECHA el 15/11.** Se clonó el kit, se quitó el actualizador de n8n, se copió el material de F7 a `referencia-f7/` y se armaron el `.env` de desarrollo y el entorno de Python. Las 269 pruebas del kit pasan.
2. **Pasarle F7:** el mismo prompt y lo que hoy hace n8n alrededor del modelo: saludo, «borrar», buffer, etiqueta humano, solo bandeja 1 y forma de partir las respuestas.
3. **Las tres herramientas en código:** precios (planilla oficial), multimedia (catálogo de Drive) y derivación a Candela.
4. **Pruebas sin clientes:** primero local con casos reales; después en el VPS, en paralelo, conectado a una cuenta de Chatwoot de pruebas.
5. **Cambio:** Mateo apunta Chatwoot al kit y apaga n8n sin borrarlo.

**Etapas 2 y 3 en la web de pruebas local: HECHAS el 15/11, a pedido de Mateo.** El código está en `src/agente/f7/` y se activa con `AGENTE=f7` en el `.env`. El prompt está en `prompts/f7/SYSTEM_PROMPT_F7_V1.md`. Las piezas se compararon con el código de n8n y dieron igual. Lo que las herramientas mandarían a Chatwoot se muestra en la web. Los precios se leen en vivo del XLSX público de la planilla oficial (en n8n se usa la API de Sheets). La conexión a Chatwoot se hizo el 21/11: ver «Conexión a WhatsApp por Chatwoot».

Las seis preguntas de «Al instalar» de AGENTS.md ya tienen respuesta para F7: el `.env` repite lo que hace hoy F7 (ver su cabecera). No volver a hacerlas. Siguen abiertas tres, que decide Mateo:
- la cantidad de globos;
- los mails de aviso;
- leer fotos.

## Conexión a WhatsApp por Chatwoot (21/11)

Pedido de Mateo del 21/11: conectar este agente a la línea de WhatsApp de F7 (cuenta 1 de Chatwoot, bandeja 1, hoy apuntada a n8n) para que los dueños lo prueben. **El código está hecho y probado en local. Subirlo a GitHub lo pide Mateo; desplegar en Easypanel y cambiar el webhook de Chatwoot los hace él** (pasos en `docs/INSTALAR_EN_EASYPANEL.md`).

Con `AGENTE=f7`, `webhook_chatwoot.py` arma el servidor con `crear_app_f7`:

- `src/agente/f7/servidor.py`: arma las piezas y revisa al arrancar la base, el guion, los 8 videos (por hash) y la planilla de precios. Si falta algo no arranca; la planilla solo avisa (registro y `/salud`).
- `src/agente/f7/canal.py` (`ChatwootF7`): atiende solo la bandeja `CHATWOOT_BANDEJA_ID` (sin poner: la 1); «borrar» pasa aunque esté «humano»; adjuntos sin pie de foto; pase a Candela (humano → abrir → asignar al usuario 3 → verificar).
- `src/agente/f7/produccion.py` (`AtencionF7`): carga la conversación, corre **el mismo turno de la web de pruebas**, guarda y manda todo al final, en el orden del turno. Si el turno falla, no sale ni se guarda nada.
- `src/agente/f7/estado.py`: por conversación, la memoria, la época, lo ya mandado y los registros de las herramientas (tabla `f7_conversaciones`), más una fila por turno con su detalle (`f7_turnos`). Postgres en el servidor, SQLite en local. Las etiquetas no se guardan: se leen de Chatwoot en cada turno.
- `src/agente/f7/lector.py`: los audios entran como texto, sin agregados; fotos, videos y citas no se leen (igual que en n8n).
- `recursos/f7-media/`: los 8 videos del catálogo de piezas viajan dentro de la imagen (hasta el 31/12 había también 6 fotos). No se usa Drive.
- Del kit se tocó lo mínimo: `web/webhook.py` (parámetro `f7`), `canales/buffer.py` (`descartar`), `webhook_chatwoot.py` y el Dockerfile.

Decisiones que tomó Claude al construirlo, avisadas a Mateo (las puede cambiar):

- Los videos como copias dentro del agente, no desde Drive (D6 del mapa).
- Base propia del proyecto en Easypanel; el agente arranca sin el historial de n8n (D4 y D5).
- Si el turno falla o Chatwoot rechaza un envío, el cliente no ve el error y la charla pasa a Candela («humano» + asignada), sin confirmación. Para devolverla al agente: sacar la etiqueta o escribir «borrar».
- Un audio que no se puede escuchar (sin `OPENAI_API_KEY` o con error) también pasa a Candela, sin contestar.
- Después de una foto o un video se espera hasta unos 15 s a que WhatsApp confirme la entrega antes de mandar lo que sigue, para que no llegue desordenado. Entre mensajes, 2 s como en n8n.
- Sin «escribiendo…», visto ni tope diario (extras del kit apagados, como hasta ahora).

Desde el 21/11 a la tarde está **en producción**: el servicio `agente_f7_kit` de Easypanel responde en `https://agentkitf7.teotec.org` (ver su `/salud`) y el webhook 10 de Chatwoot apunta ahí. Una revisión independiente del código encontró fallas en casos raros (pase que no queda asignado, video rechazado por WhatsApp, audio que no se entiende o que dice «borrar», una persona que toma la charla mientras el agente piensa, «borrar» en medio de un envío); se corrigieron ese día. Quedó sin corregir: un despliegue con charlas en curso corta esas respuestas (conviene desplegar sin movimiento).

Qué se probó: las pruebas de `tests/test_f7_produccion.py` (modelo y Chatwoot de mentira); los 14 archivos subidos por HTTP real a un Chatwoot de mentira (llegaron idénticos); el servidor real en modo F7 con «borrar», otra bandeja, token equivocado, foto y audio; las consultas de la base contra un Postgres embebido. **Qué no se probó:** WhatsApp y Chatwoot reales, el modelo real corriendo en el servidor y el conector de Postgres en el servidor. Eso se ve recién al desplegar.

## Conversación 14 de Chatwoot (24 y 25/11)

El dueño de F7 probó el agente por WhatsApp el 21/11 (conversación 14 de Chatwoot). Mateo pidió corregir lo que salió mal y repetir esas mismas conversaciones. Sus definiciones (son guion):

- **«Pendiente de confirmación» no se dice nunca.** En una cotización parcial sale solo lo que se pudo cotizar; lo que falta se pregunta después (`continuacion_obligatoria`) o pasa a Candela. `mensaje()` en `precios/motor.py`.
- **Lista de productos.** Si el cliente no nombró un producto y pide que le muestren («mostrame», «sí», «qué tienen»), sale tal cual: «Ofrecemos fundas a medida, fundas tipo tapizado, alfombras y cubrevolantes. ¿Te gustaría conocer más en detalle alguno de esos productos?». La pregunta del paso 1 y esa lista van una sola vez cada una. Si después acepta sin elegir, se manda el material de los cuatro. Está en el paso 1 del guion, en los avisos del turno (`lista_de_productos` en `turno.py` y `prompt.py`) y en `pregunta_de_productos_tal_cual` de `salida.py`. Cuando el código sabe qué frase toca (pide precio sin nombrar producto, o pide que le muestren), sale esa frase escriba lo que escriba el modelo.
- **La pregunta de retapizar (paso 1 bis) no se hace** a quien elige el tipo tapizado que el agente ya le ofreció (lista, video comparativo o su video), ni se repite si ya se hizo o el cliente ya la contestó. `sin_pregunta_de_retapizar` en `salida.py`. «La segunda», «las completas», «completas en cuero», «todo cuero» después de ofrecer las dos fundas es tipo tapizado (`elige_tipo_tapizado` en `prompt.py`).
- **Varios vehículos, mismo producto.** El primero con su texto completo y los siguientes cortos: con envío y fundas a medida, «…tiene un valor de $X para tu Hilux en el diseño y color que elijas» (más los dos párrafos) y, en mensaje aparte, «Para tu Renegade tiene un valor de $Y»; en los demás casos, «Para tu Renegade sale $Y.» en el mismo mensaje. Se usa «tu» y no «la/el» para no errarle al género. El texto de envío de fundas a medida ya no se pierde si el pedido tiene otros productos. Con más de un vehículo la pregunta del año nombra cuál («De qué año es tu Renegade?»).
- **Tipo tapizado y años (25/11): «vale de ese año en adelante».** En la hoja TIPO TAPIZADO una fila con año cubre desde ese año hasta el anterior al de la fila siguiente del mismo vehículo. Al cliente se le nombra el vehículo con su año, no con el de la fila. `rangos_de` en `resolver()`. Desde el 1/12 vale en todas las hojas (ver «Varias opciones del mismo modelo» en Precios).

Otras correcciones de esa tanda:

- El silencio después de «Envío» lo causaba `sin_pregunta_de_comparacion`, que borraba la aclaración «¿cuál de estas opciones corresponde a tu vehículo: 208 GT o 208?». Ahora saca solo la pregunta fija, y los filtros del texto final no tocan lo que deja dicho una herramienta (`corregir_lo_del_modelo`).
- **Ráfagas de mensajes** (`web/webhook.py`, `canales/buffer.py`, `f7/produccion.py`): los lotes que esperan turno se contestan juntos, y una respuesta pensada antes de que llegara el mensaje siguiente no sale (como mucho dos descartes seguidos). Además el mismo mensaje no se manda dos veces dentro de 90 segundos, salvo que el cliente haya preguntado algo: en la conversación 27 (30/11) «cuanto sale?» antes de elegir envío o taller quedó sin respuesta, porque la respuesta repetía la pregunta de modalidad. Decisión de Mateo: se le repite la pregunta (`pregunto` en `turno.py`).
- Dirección, horario y link de ubicación salen cada uno en su mensaje.

Verificado repitiendo las tres pruebas de la conversación 14 contra el modelo real, con los mismos mensajes y tiempos, en un servidor local con un Chatwoot de mentira. **Sin resolver, esperan a Mateo:** los videos y las fotos salen sin un texto que diga cuál es cuál (hace falta su frase), y la fila «PARTNER 2018» de TIPO TAPIZADO no tiene importes en la planilla.

## Promo de diciembre (1/12)

Pedido de Mateo del 1/12/2026: los dueños aplican valores promocionales y el agente tiene que avisarlo. Eran hasta el 31/12; **ese día los dueños pidieron extenderlos hasta el 1 de enero**: los cuatro textos dicen «VALOR PROMOCIONAL HASTA EL 1 de ENERO» (antes, «HASTA 31 de DICIEMBRE») y la promo termina un día después, para que el precio coincida con lo que dice el mensaje (`FIN` en `promo.py`; si se vuelve a correr, cambiar las dos cosas y el aviso al modelo). **Hasta el 1/1/2027 inclusive (hora de Argentina)** los precios salen de la copia de la lista con los valores de diciembre (https://docs.google.com/spreadsheets/d/1Dt6udq6u6O3mt4A7yj1CvkqYvcQkusWlqCn7P2Vn8gY/edit): misma forma que la oficial; solo cambian fundas a medida y tipo tapizado, que traen una columna nueva, CREDITO. **Desde el 2/1/2027 vuelve todo solo** a la planilla oficial y a los textos de siempre. Todo está en `src/agente/f7/precios/promo.py`.

- El juego completo de fundas a medida y de tipo tapizado (de a un juego) se cotiza con los textos de Mateo, tal cual, uno por modalidad: en el taller con el valor de EFECTIVO y con envío con el de TRANSFERENCIA, con cualquier medio pedido. «3 cuotas de $X» es la columna CREDITO (el total en 3 cuotas) dividida por 3 y redondeada para arriba: da los $142.451 y $211.468 de sus textos. `texto_de_diciembre` en `motor.py`.
- Después de la cotización va la pregunta de su modalidad. **Desde el 31/12, en un mensaje aparte** (antes, al final del último mensaje; ver «Pregunta de cierre en un mensaje aparte»). En el taller: «Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo por transferencia?». Con envío: «Quisieras aprovechar el valor en transferencia o en 3 cuotas?». El texto de diciembre va solo en su mensaje. Con varios vehículos, cada uno de los siguientes va aparte («Para tu X tiene un valor de $Y», sin cuotas).
- Si la fila trae la columna CREDITO, ese es el importe de las cuotas en cualquier cotización (`_con_cuotas`); si no, como siempre, el de transferencia.
- El prompt del turno avisa la promo (`AVISO_PROMPT`): las dos preguntas, que las cuotas son los miércoles, viernes y sábado, que no se menciona el 10% por transferencia y que, si preguntan por un descuento, pasa a Candela.
- **Decisión de Mateo del 1/12, después de probar con el modelo real:** la respuesta a esa pregunta la resuelve el código, sin el modelo (`respuesta_a_la_pregunta` en `promo.py`, `_responder_a_la_promo` en `turno.py`).
  - Si elige cómo pagar o encargar («en 3 cuotas», «dale, por transferencia»), pasa a Candela (avance_compra) sin volver a cotizar. Antes repetía la cotización o quedaba en silencio.
  - Si en el taller dice que quiere ir a verlos, salen la dirección, el horario y el link del guion, cada uno en su mensaje.
  - Con un día o una hora, o con una pregunta de precio, sigue el camino de siempre.
- Probado: 65 pruebas nuevas en `tests/test_f7_promo_diciembre.py`, también por el camino de producción con un Chatwoot de mentira. `tests/conftest.py` fija el reloj después de la promo, así las demás pruebas dan igual cualquier día. La planilla real de diciembre da los textos de Mateo. Contra el modelo real: fundas y tipo tapizado, envío y taller, y la re-prueba de las respuestas (en `_responder_a_la_promo` no se llama al modelo).
- **Avisado a Mateo, sin tocar:**
  - Tipo tapizado con envío sale $539.242, lo que dice la planilla en 41 de sus 42 filas, y no los $539.000 de su texto. Si lo corrigen en la planilla, el agente lo toma en el momento.
  - Los textos van tal cual, también «miércoles , viernes»; «$ 211.468» sale «$211.468».
  - «¿Hay alguna promo?» sigue pasando a Candela (guion).
  - Vistos en las pruebas y anteriores a este cambio: «colocadas en el taller» no se reconoce como taller; «quiero fundas, no retapizar» después de pedir tipo tapizado cotiza fundas a medida; una vez salió dos veces «Hacemos envíos a todo el país…».

**Campaña del 6/12 (pedido de Mateo, antes de mandarlo a producción):** 11 conversaciones como clientes comunes (36 mensajes) contra el modelo real y la planilla real de diciembre, con Chatwoot de mentira. Transcripciones en `datos/prueba-diciembre-2026-12-06.json`. Todos los importes coinciden con la planilla. Los textos internos que escribió el modelo no le llegaron al cliente.
- Errores:
  - C02: «fundas tipo tapizado para un corolla» → pregunta de retapizar → «no no, fundas, no quiero retapizar» → cotizó fundas a medida (segunda vez que pasa).
  - C03: cotizadas las dos fundas, «me gustan más las completas» quedó sin respuesta.
  - C06: «dale en 3 cuotas» después de cotizar la alfombra (la pregunta de la promo había salido antes, con las fundas) recotizó la alfombra en vez de pasar a Candela.
  - C07: «y para una hilux 2020 también» recibió el mismo mensaje que la Ranger, sin nombrar la Hilux (mismo precio, el texto repetido se reenvía igual).
- Para mejorar: solo delanteras (2 plazas) sale con el texto de siempre, por transferencia también en el taller, sin promo ni pregunta; «y si pago en efectivo?» en el taller reenvía la cotización entera; después del video se mandaron 5 fotos de diseños sin pedirlas; demoras de hasta 57 s; nombres de fila de la planilla en el combo («Etios Nuevo y Viejo», «Hatch & Sedan (Todos)»).

**Correcciones del 8/12 (decisiones de Mateo sobre esa campaña; son guion):**
- C02: si pidió «fundas tipo tapizado» y a la pregunta de retapizar contesta que quiere fundas («no no, fundas, no quiero retapizar», «las que van por encima»), son las tipo tapizado: su video y su precio. Es lo que ya decía el paso 1 bis («seguí el recorrido con el producto que nombró»). El turno lo detecta (`_fundas_tipo_tapizado` en `turno.py`) y avisa al modelo («FUNDAS TIPO TAPIZADO» en `prompt.py`); si igual pide fundas a medida, las herramientas lo cambian (`_fundas_que_son_tipo_tapizado` en `precios/herramienta.py`, `_regla_de_tipo_tapizado` en `multimedia/herramienta.py`). Deja de valer si después nombra las fundas a medida o pide comparar.
- C03: con las dos fundas cotizadas y la pregunta de la promo al final, «me gustan más las completas» se toma como tipo tapizado y recibe solo esa pregunta otra vez, sin el modelo y sin recotizar (`eligio_lo_cotizado` y `pregunta_de` en `promo.py`, «repreguntar» en `_responder_a_la_promo`). Si además pregunta algo, contesta el modelo. Después de la promo las cotizaciones no traen pregunta: ahí sigue el modelo, como antes.
- C05, nombres: el vehículo se nombra como lo nombró el cliente, nunca con el nombre de la fila (`nombre_natural` y `palabras_dichas` en `vehiculos.py`; el turno pasa los mensajes del cliente en `ContextoTurno.textos_cliente`). Con el año que dio (regla del 25/11) y con la cabina si la dijo. Un modelo que es solo un número lleva la marca del bloque de la planilla («Peugeot 208 2019»). Línea nueva en ESTILO Y LÍMITES del guion: «Nombrá el vehículo como lo nombró el cliente…».
- C05, «todo junto»: dice el total de la compra (`TOTAL_DE_LA_COMPRA` en `motor.py`): «Por el juego completo de fundas a medida (5 plazas), la alfombra termoformada y el cubrevolante para tu Etios 2018, el total de la compra es de $822.679 por transferencia.»
- C07: toda cotización nombra su vehículo, también con uno solo. Los textos de diciembre y el de envío llevan «para tu X» después del importe.
- C04 está bien como está (Mateo). C06, C10 y C11 no se tocaron: no los pidió.
- Pruebas: `tests/test_f7_campana_6_12.py`; se actualizaron los textos esperados de `test_f7_precios.py` y `test_f7_promo_diciembre.py`.
- Re-prueba contra el modelo real (pedido de Mateo): C02, C03, C05 y C07 con los mismos mensajes del 6/12, más C01 y C04 de control (21 mensajes). Los cuatro errores quedaron corregidos y los controles siguen igual. Transcripciones en `datos/reprueba-diciembre-2026-12-08.json`; página: https://claude.ai/artifact/Aujm4NwqzJvCgoGqrVpEyv.
- Visto en la re-prueba y sin tocar: en C02 y C07 la frase «Hacemos envíos a todo el país…» salió dos veces, una con tildes y otra sin. Es anterior a estos cambios (ya se vio el 1/12). Espera a Mateo.

## Ronda del 14/12 (pedido de Mateo: buscar errores como cliente real, tope USD 6)

36 conversaciones (129 mensajes, unos USD 2,90) contra el modelo real y la planilla de diciembre, con `AgenteF7` directo (sin Chatwoot, sin el camino de producción). Escenarios de Mateo: precio sin producto y elige fundas; retapizar y termina en tipo tapizado; «solo las butacas delanteras»; combos; efectivo y cuotas; cómo es el proceso con envío y en el taller; más situaciones sueltas. Transcripciones en `datos/prueba-2026-12-14.json`; página: https://claude.ai/artifact/Tb25mvswZKsSfiDv4T5ZNZ. 13 con errores, 9 para mejorar, 14 bien. Mateo marcó ese mismo día qué corregir: ver «Correcciones del 14/12», más abajo. Lo que no marcó sigue sin tocar.

- Errores:
  - Después de la pregunta de cierre de la promo, una pregunta que nombra cuotas, transferencia o efectivo («En cuotas es lo mismo?», «las 3 cuotas son con tarjeta?», «qué diferencia hay entre transferencia, efectivo y cuotas?») se toma como elección de pago y pasa a Candela sin respuesta (`respuesta_a_la_pregunta` en `promo.py`).
  - Alfombra de Polo: al cliente le llegan «La descripción de años está incompleta o es ambigua», «Hay que confirmar la variante» y «Opción publicada: …»; con el año confirmado no cotiza y pasa a Candela (fila «Polo / Polo track +2018»).
  - «lo coloco ahí» y «en el taller de ustedes» no se reconocen como taller (`modalidad.py`; «en el taller» sí): repite la pregunta y después queda en silencio.
  - «no perdón, alfombras quería» (cambió de producto antes de elegir modalidad): silencio, la respuesta se descartó por repetida.
  - «Sandero Stepway» ofrece la lista «SANDERO o STEPWEEY?» con los rótulos de la planilla.
  - Al explicar por qué las cuotas dan más, el modelo nombró el «10% de descuento exclusivo por transferencia».
  - «Hacemos envíos a todo el país…» sale dos veces cuando el primer pedido es de alfombras (se repitió 2 de 2).
- Para mejorar: las preguntas de proceso (plazo, seña en el taller, costo y tiempo de envío, quién coloca) casi siempre pasan a Candela sin respuesta, también las que el guion contesta; «cuál es la diferencia?» después de la pregunta de retapizar se explica con palabras del modelo y sin pregunta de continuación; tipo tapizado sin medidas invita al taller a quien eligió envío; total en cuotas mayor que por transferencia con el texto «sin interés»; reparación de cuero queda sin siguiente paso.

**Correcciones del 14/12 (decisiones de Mateo sobre esa ronda; son guion).** Probadas con el modelo de mentira (`tests/test_f7_ronda_14_12.py`), contra la planilla real de diciembre y, el 15/12, contra el modelo real (ver «Re-prueba del 15/12», más abajo). El guion anterior quedó en `datos/guion-antes-de-las-correcciones-2026-12-14.md`.

- **Aviso del pase (A1).** Ya no dice «La conversación quedó asignada a Candela para continuar con tu consulta.». Ahora: «Aguardame un momento y ya te respondo». La frase la propuso Claude; Mateo la puede cambiar (`ACK` en `derivacion/motor.py`).
- **Responder antes del pase (A1).** Si el turno pasa a Candela y el cliente además preguntó algo que el guion contesta (plazo, garantía, horario, dirección), esa respuesta sale antes del aviso. Sin importes, sin preguntas y sin nombrar el pase. `_responder_antes_del_pase` en `turno.py`, `respuestas_antes_del_pase` en `salida.py` y una línea en RESULTADOS del guion.
- **Cuotas y medios de pago (A2, E1, E5, B2).** Preguntar por las cuotas o por un medio («En cuotas es lo mismo?», «las 3 cuotas son con tarjeta?») no es elegir cómo pagar: no pasa a Candela (`respuesta_a_la_pregunta` en `promo.py`). Las 3 cuotas son con tarjeta de crédito (guion y `AVISO_PROMPT`). Si ya tiene la cotización y pide las cuotas, va sola: «Para tu Gol Trend podes abonar en 3 cuotas de $X cada una con tarjeta de crédito los días miércoles, viernes y sábado» (`CUOTAS_PARA` en `promo.py`, `solo_cuotas` en `motor.py`). El texto lo armó Claude con la frase de Mateo.
- **Envío o taller, como lo diga (A3).** La respuesta a la pregunta de modalidad se lee con libertad («lo coloco ahí», «en el taller de ustedes», «voy yo», «mandámelo»): `respuesta_a_la_pregunta` en `modalidad.py`, solo para el mensaje que contesta esa pregunta. Si el código no la reconoce y el modelo sí, vale la del modelo (`acepta_modalidad_del_modelo`), y queda anotada hasta que el cliente vuelva a nombrar el envío o el taller (`modalidad_leida`). Una pregunta («cuánto sale el envío?») o decir dónde vive sigue sin ser elección.
- **Video comparativo (B1, B2, B3).** Si a la pregunta de retapizar contesta preguntando la diferencia, con dudas o con «fundas» sin decir cuáles, van el video comparativo y «Cual de las dos opciones se adapta mas a lo que estas buscando?», sin el modelo (`_comparar_las_fundas` en `turno.py`). «La primera» es fundas a medida; «la segunda» o «la última», tipo tapizado (`elige_fundas_a_medida` y `elige_tipo_tapizado` en `prompt.py`). Sigue valiendo C02: quien había pedido «fundas tipo tapizado» y contesta «fundas» va a tipo tapizado.
- **Sin 10% ni «valor de lista» en la promo (D1).** Las oraciones que los nombran no salen (`sin_descuento_por_transferencia` en `salida.py`). Si preguntan por qué en cuotas da más, pasa a Candela.
- **Siempre se define un modelo y sin textos internos (D2).** Con una sola fila se cotiza esa, aunque el rótulo sea raro («Polo / Polo track +2018…») o el año caiga en el cambio de modelo. Ya no existe «Opción publicada: …». Lo que el cliente no puede resolver (una lista de una sola opción, importes distintos, plazas que no coinciden) pasa a Candela sin texto. La lista que queda nombra los vehículos como nombres («Partner o Berlingo»).
- **Sin mensajes repetidos (D6).** Un texto igual a otro del mismo turno no sale (`_mandar_texto` y `_sin_repetidas` en `turno.py`).
- **La pregunta del año dice por qué (D6).** «De qué año es tu vehículo? Pregunto para confirmar que contemos con las medidas para la alfombra» (o «las fundas», «las fundas tipo tapizado»). `RAZON_DEL_ANIO` en `motor.py`.
- **Nombres de dos modelos (G1).** «Sandero Stepway» ya no pregunta «SANDERO o STEPWEEY?»: con dos modelos de la misma marca nombrados juntos, el vehículo es el de la última palabra (`por_la_ultima_palabra` en `vehiculos.py`). También «Duster Oroch», «Fox Suran» y «Gol Saveiro». Con marcas distintas (funda de baúl «Corolla Cross», «Partner Berlingo») sigue la lista. Reemplaza la regla anterior de preguntar cuando se nombran dos modelos.
- **Avisado a Mateo, sin definir:**
  - El Polo sin año pregunta el año (hay una sola fila, desde 2018); con el año cotiza.
  - Alfombra de Saveiro sin nombrar la cabina (solo hay cabina simple) pasa a Candela.
  - Si la tarjeta Naranja entra en las 3 cuotas.
  - El total del combo en cuotas sigue diciendo «sin interés» y da más que por transferencia.

**Re-prueba del 15/12 contra el modelo real (pedido de Mateo: las mismas conversaciones más variantes).** Las 12 conversaciones marcadas, con sus mismos mensajes, y 39 variantes: 51 conversaciones, 170 mensajes contando las corridas repetidas, unos USD 4,40. La primera tanda se cortó porque la cuenta de Anthropic quedó sin saldo; Mateo cambió la clave y se terminó. Transcripciones en `datos/reprueba-2026-12-15.json`; página: https://claude.ai/artifact/VNbDmumPmd92jb3XwRctF4. Resultado final: 42 bien, 9 para mejorar, 0 con errores. Lo que Mateo marcó el 14/12 respondió bien con el modelo real.

- **Fallas nuevas que aparecieron y se corrigieron ese día** (con pruebas en `tests/test_f7_ronda_14_12.py`; todas menos la última se volvieron a correr con el modelo real):
  - B2: cuando el modelo pide dos precios en un mismo turno salía «para tu Amarok 2026» (el año de la fila) y «No pude confirmar el envío de la cotización». Ahora el año se nombra solo si el cliente lo dijo (`vehiculo` en `precios/motor.py`) y un segundo pedido distinto en el mismo turno se cotiza (`precios_del_turno` y `precios_anteriores` en `precios/herramienta.py` y `local.py`).
  - B2: «que diferencia hay entre pagar por transferencia, efectivo o las cuotas?» entraba como fase multimedia por «diferencia» y el modelo pasaba a Candela. Ahora es fase de cotización (`_F_ENTRE_MEDIOS` en `prompt.py`) y el aviso de la promo lo dice más claro (`AVISO_PROMPT`). Salen las 3 cuotas.
  - B2: quien eligió tipo tapizado («la segunda») recibía también la cotización de fundas a medida. La elección queda anotada (`tipo_tapizado_elegido` en el registro del turno) y vale hasta que nombre las fundas a medida, «las otras», «la primera» o pida comparar (`_deja_el_tipo_tapizado` en `turno.py`). Usa el mismo mecanismo que C02 (`fundas_tipo_tapizado`).
  - VE2: «hola fundas para clio mio, las coloco ahi» (el taller dicho en el mensaje del pedido, antes de la pregunta) no se reconocía. Ahora vale si la lectura libre del código y la del modelo coinciden (`modalidad_que_debe_coincidir` en `local.py`, `turno.py` y `precios/herramienta.py`).
  - VB3: con las fundas a medida ya cotizadas, pidió comparar y contestó «me quedo con las primeras»: silencio. Ahora recibe la pregunta de su cotización, sin el modelo, igual que C03 (`_responder_a_la_promo`).
  - VE3: «Ford Fiesta Kinetic» ofrecía «Eco Kinectic o Fiesta o Fiesta Kinect o Fiesta Max / Xl?». Ahora la versión se busca dentro del modelo que el cliente nombró: FIESTA KINECT; «Ka Kinetic» es el Ka y «Focus Kinetic», el Focus (`por_la_ultima_palabra` en `vehiculos.py`). «Ecosport kinetic» y «Corolla Cross» siguen como antes.
  - VE3: «listo, voy a verlas» en el taller recibía un texto del modelo. Ahora cuenta como querer visitar: dirección, horario y link (`_RX_QUIERE_VISITAR` en `promo.py`). Sin volver a correr con el modelo real.
- **Visto y sin tocar, esperan a Mateo:**
  - Tracker 2019 en tipo tapizado: la planilla solo trae «Tracker 2026» y pasa a Candela (VB4).
  - «Las cuotas son sin interés?» recibe las cuotas, sin un sí o un no (VE4).
  - Un año suelto que nadie pidió («2018») queda sin respuesta (VD10); con «sumale» sale el total del combo y no el precio de la alfombra sola (D6).
  - «Cuánto me queda en efectivo?» en el taller sigue reenviando la cotización entera (E1, VE3).
  - Demoras de 52 y 69 s en el último mensaje de B2.
  - Siguen abiertos los cuatro puntos de «Avisado a Mateo, sin definir» y el de tipo tapizado sin medidas con envío (B1).

## Prueba como los dueños (17/12)

Pedido de Mateo: simular conversaciones como las que hacen los dueños (Alan, conversación 14 de Chatwoot, y Melanie, conversación 10), con tope de USD 4. 24 conversaciones contra el modelo real y la planilla de diciembre; 9 fallaron, se corrigieron y se repitieron (117 mensajes, USD 3,41). Resultado final: 19 bien, 5 para mejorar, 0 con errores. Transcripciones en `datos/prueba-duenos-2026-12-17.json`. Pruebas en `tests/test_f7_duenos_17_12.py`. Subido a GitHub el 17/12 a pedido de Mateo; el despliegue en Easypanel lo hace él.

- **Auditoría de precios, sin el modelo:** unas 280 formas de nombrar el vehículo en fundas a medida, por envío y taller, contra la planilla real: 546 cotizaciones bien, 0 mal. Antes se corrigió la búsqueda (`precios/vehiculos.py`, `precios/motor.py`): RAM, Range Rover, Gol Power, alfombra de Vento 2011-18; «Corolla Cross» y «C3 Aircross» no toman el precio del Corolla ni del C3 si la hoja no los tiene.
- **No se pregunta el año si no cambia el precio** (208, Ranger): `igual_con_cualquier_anio` en `motor.py`. Lo decidió Claude a partir de D2 (14/12); reemplaza en esos casos la regla del 1/12. Avisado a Mateo.
- **Alfombra de SW4 sin más** cotiza la de 1ra y 2da fila, no el combo con baúl. Lo decidió Claude; Mateo lo tiene que confirmar.
- Lo que se corrigió de la conversación:
  - Si suma alfombra o cubrevolante con vehículo y modalidad ya definidos y el modelo no cotiza, cotiza el código (`_cotizar_lo_agregado` en `turno.py`).
  - «Los dos precios en efectivo y en cuotas»: el turno le dice al modelo qué se cotizó (`productos_cotizados`, aviso «YA COTIZADO»).
  - «Sale lo mismo en crédito?» recibe las 3 cuotas (`_pregunta_por_las_cuotas` en `precios/herramienta.py`). No sale ninguna oración que diga que en cuotas es el mismo valor.
  - «Cómo se abona en 2 veces» se contesta sin el modelo (`dos_partes` en `promo.py`). Texto armado por Claude con las palabras de las cotizaciones de Mateo.
  - Antes del pase se saca solo la oración que nombra a Candela, no el párrafo entero: el plazo sale.
  - «Precio / Partner / Hacen envíos» contesta «Si, hacemos envios a todo el pais» antes de la pregunta por el producto.
  - «Fundas completas en cuero» permite mostrar el tipo tapizado; preguntar la diferencia ya no cuenta como elegirlo.
  - Después de la presentación de fundas, si falta la modalidad y el modelo no pregunta nada, la pregunta la agrega el código. Un vehículo, un año o un producto nuevo después de esa pregunta ya no queda en silencio. Estos dos están probados solo con el modelo de mentira.
- **Esperan a Mateo:** si «lo confirma Candela» (logo, tiempo de envío) debe pasar la conversación; «qué me recomendás?» después de la pregunta de modalidad se entiende como envío o taller; «en efectivo qué precio tendría?» reenvía la cotización entera; el total del combo en cuotas dice «sin interés» y da más.

**Prueba con Sonnet 5.5 (17/12, pedido de Mateo, tope USD 2).** Producción sigue en `claude-sonnet-5`. 11 de las 24 conversaciones y 3 repeticiones (63 mensajes, a lo sumo USD 1,70) con `MODELO_CLAUDE=claude-sonnet-5-5`, sin tocar el código: 6 bien, 3 para mejorar, 2 con errores. Transcripciones en `datos/prueba-sonnet-5-5-2026-12-17.json`. Importes iguales a los de Sonnet 5; más rápido (5 s por mensaje contra 7,6).
- Errores: «es el GT» después de cotizar el 208 queda en silencio (2 de 2; el GT vale más). «En el punto de venta» después de mostrar los diseños no se tomó como taller, porque el modelo no había repetido la pregunta de modalidad; repitió la pregunta y la reserva pasó a Candela sin precio (1 de 2).
- Falla del código, no del modelo: si el primer pedido fue «en cuotas», «sale lo mismo en crédito?» reenvía la cotización entera (`_pregunta_por_las_cuotas` no contempla ese caso). Sin corregir.

## Pregunta por el vehículo (24/12)

Pedido de Mateo (conversación 10, Melanie por WhatsApp): el agente preguntó «Qué modelo de vehículo tenés?». **La pregunta por el vehículo es siempre «Qué modelo de vehículo buscas proteger y renovar?»** (es guion). Mateo la escribió «Que modelo…»; se dejó con tilde en «Qué», como el resto de las preguntas del agente, y sin signo de apertura.

- Guion: pasos 2 y 3 (y el 1 bis remite al 3). Antes decía «preguntá solo el modelo», sin frase. Copia anterior en `datos/guion-antes-de-la-pregunta-del-modelo-2026-12-24.md`.
- Código: `PREGUNTA_MODELO` en `precios/motor.py` (reemplaza «Confirmá la marca y el modelo del vehículo.», que venía de n8n) y `pregunta_del_modelo_tal_cual` en `salida.py`, que cambia por la frase cualquier otra forma de preguntar o pedir el vehículo. No toca la pregunta del año, la de la cabina, la lista de opciones ni la del diseño de la funda («qué modelo te gusta más?»).
- Pruebas: `tests/test_f7_pregunta_del_modelo.py`. Probado solo con el modelo de mentira: falta verlo con el modelo real.
- Sin tocar: «Creo que tuviste una confusion, repetime tu modelo de vehiculo…» (cuando no se encuentra el vehículo) sigue igual.

## Messenger e Instagram (23 y 24/12)

Pedido de Mateo: que el agente atienda también Messenger e Instagram. Entran por Chatwoot, como WhatsApp.

- **Messenger: conectado a Chatwoot el 23/12 por Mateo.** Bandeja **4** («F7 - Fundas a Medida», página de Facebook). Chatwoot usa una app de Meta de Mateo. Mateo confirmó el 24/12 que los mensajes enviados desde Chatwoot les llegan a los clientes.
- **El agente (24/12):** `CHATWOOT_BANDEJA_ID` acepta varias bandejas separadas por coma. Para atender WhatsApp y Messenger va `1,4` (`bandejas_de` en `canal.py`). Sin poner sigue siendo la 1. El mismo guion, precios y pase a Candela. Se desplegó así el 24/12. **Desde el 30/12 la variable va en `1`** y Messenger se suma cuando un dueño manda «activar» (ver «activar» suma Messenger e Instagram).
- **Convivencia con las personas:** lo que Melanie o Alan contestan directo desde Facebook entra a Chatwoot como mensaje saliente, pero el agente no lo ve ni lo tiene en su memoria. El 24/12 a las 14:30 se les puso «humano» a las 53 conversaciones de Messenger que ya existían (hasta la #80), para que el agente tome solo las nuevas. Para tomar una charla hay que ponerle «humano» en Chatwoot.
- **Sin probar:** videos por Messenger, la confirmación de entrega en ese canal y el modelo real atendiendo ahí. Las pruebas son con Chatwoot de mentira (`tests/test_f7_produccion.py`).
- **Nombres «John Doe»:** Chatwoot los pone cuando Facebook no le deja leer el perfil. Falta que Meta apruebe «Business Asset User Profile Access» en la app. No frena al agente.
- **Instagram: conectado a Chatwoot el 30/12.** Bandeja **5** («f7automotriz»). La conexión usa «Unified Login» con la misma app de Meta que Messenger («F7 APP», 1586411533247202; configuración 29995658823425294). Antes Chatwoot apuntaba a otra app y por eso la bandeja no se creaba.
  - Chatwoot necesita para esto tres claves de cifrado (`ACTIVE_RECORD_ENCRYPTION_*`), iguales en sus dos servicios de Easypanel. No hay que perderlas ni cambiarlas: las tiene Mateo.
  - Para reconectar, el Facebook de quien lo haga tiene que tener un rol en «F7 APP» (el de Mateo lo tiene); si no, Meta muestra «Función no disponible». Al volver a Chatwoot hay que elegir la cuenta y tocar «Connect account».
  - El agente la atiende desde que un dueño manda «activar» (ver «activar» suma Messenger e Instagram).
  - **Sin comprobar:** que entren mensajes de clientes que no tienen rol en la app. Meta avisa que para eso puede pedir la revisión de la app.

## Costo del envío (24/12; «gratis» desde el 31/12)

Pedido de Mateo (conversación 10): después de la cotización con envío, «Y el envio?» pasó a Candela sin respuesta. Esa pregunta es si el envío tiene algún cargo. **Regla de Mateo (es guion): en fundas a medida y tipo tapizado el envío es gratis; en los demás productos va a cargo del cliente.**

**Cambio de Mateo del 31/12:** antes decía «está incluido dentro del precio». No se dice más, de ninguna forma: si está incluido, quien lo retira o lo coloca por su cuenta puede pedir que se lo descuenten.

- Frases, armadas por Claude con las palabras de Mateo (las puede redactar de nuevo): «El envío es gratis» y «El envío va a cargo del cliente». Con productos de los dos grupos: «En las fundas a medida el envío es gratis» y «En los demás productos el envío va a cargo del cliente», cada una en su mensaje.
- Guion: bloque de envíos. Antes mandaba a Candela toda pregunta por el costo del envío; medidas y compatibilidad siguen pasando. Copias anteriores en `datos/guion-antes-del-costo-de-envio-2026-12-24.md` y `datos/guion-antes-del-envio-gratis-2026-12-31.md`.
- Código: `src/agente/f7/envio.py` y su llamada en `turno.py`. Contesta sin el modelo cuando el cliente ya eligió envío, ya tiene una cotización y el mensaje pregunta solo eso («y el envío?», «cuánto sale el envío?», «el envío es aparte?»). En los demás casos contesta el modelo con el guion; si escribe que el envío está incluido, `envio_gratis_tal_cual` lo cambia por «es gratis».
- Pruebas: `tests/test_f7_costo_de_envio.py`. Sin probar con el modelo real.
- **Sin definir, avisado a Mateo:** «y el envío?» después de una cotización para el taller sigue por el modelo (el precio con envío es otro). «Cuánto tarda el envío?» sigue como estaba. La colocación en el taller sigue diciéndose «incluida» (guion: «Fundas con colocación en CABA la incluyen» y la segunda frase de objeciones): falta que diga si también pasa a «gratis».

## Catálogo de WhatsApp en lugar de las fotos (31/12)

Pedido de Mateo (conversación 10): Melanie escribió «Cuales son los diseñosv» y el agente le mandó las cinco fotos de los diseños. Desde el 29/12 el catálogo las reemplazaba solo en el paso que sigue a «Quisieras elegir el diseño y color…». **Regla de Mateo (es guion): «Las fotos no van más. Elimina las fotos de donde sea. Siempre que pregunten sobre diseños o pregunten sobre qué color puedo elegir o qué diseños tienen disponibles, catálogo, de una».** Va tal cual, en un solo mensaje de dos renglones:

```
Ingresa en este link para conocer nuestro catálogo 👇🏼
https://wa.me/c/5491156013327
```

- **Si el mensaje pide solo eso,** lo contesta el código, sin el modelo. Después del catálogo, la pregunta que estaba pendiente (envío o taller, cuál de las dos fundas) sigue esperando la respuesta.
- **Si además trae otra cosa** (el vehículo, el precio, una elección, otra pregunta), va primero el catálogo y después lo demás.
- **En el paso de elegir el diseño y el color** sigue igual: el catálogo y «Hay alguna de estas opciones que te haya gustado?».
- **Los videos no cambian.** Si piden fotos de un producto va su video (regla del 21/11) y, si ya lo tienen, el catálogo.
- **Las seis fotos** (cinco diseños y la carta de colores) se borraron de `recursos/f7-media/`, del catálogo de piezas y de lo que lee el modelo. Quedan 8 videos. Siguen en el historial de git y en el proyecto de n8n.
- Guion: líneas «Fotos/video pedidos», «Catálogo:» y «Cubrevolante:», y el paso 4. Copia anterior en `datos/guion-antes-del-catalogo-2026-12-31.md`. El mensaje se toma del guion: si se cambia ahí, el agente manda el nuevo.
- Código: `src/agente/f7/catalogo.py` (reconoce el pedido y qué más trae el mensaje) y su uso en `turno.py`; `_regla_de_fotos` y `_regla_del_catalogo` en `multimedia/herramienta.py`; `mensaje_del_catalogo` y el aviso «CATÁLOGO» en `prompt.py`. Si el modelo pide fotos o escribe el link por su cuenta, sale este mismo mensaje.
- Decisiones de Claude, avisadas a Mateo (las puede cambiar):
  - «Modelos» cuenta como diseños («qué modelos tienen?»): así preguntan casi todos los clientes. Los modelos de autos no («para qué modelos hacen?»).
  - Vale para cualquier producto, también alfombras y cubrevolantes.
  - «Qué color me recomendás?» recibe el catálogo y además la respuesta.
  - Si avisa que el link no se le abre, pasa a Candela: ya no hay fotos para mandarle.
- Pruebas: `tests/test_f7_catalogo_31_12.py`. Leído contra los 875 mensajes guardados de clientes y de pruebas: 46 lo piden. **Sin probar con el modelo real ni por WhatsApp.**
- En el `/salud`, `fotos_y_videos` pasa de 14 a 8: sirve para saber desde afuera si esta versión ya está desplegada.

## Pregunta de cierre en un mensaje aparte (31/12)

Pedido de Mateo (captura que le mandó Melanie, conversación 10): la cotización y su pregunta llegaban en un solo mensaje, «un choclo enorme». **Regla (es guion): «Primero la cotización y por último» la pregunta, en otro mensaje, «todas las veces que se envíe una cotización y se haga esa pregunta».**

- La cotización queda tal cual estaba, sin la pregunta al final. La pregunta sale enseguida, a los 2 segundos, como el resto de los mensajes. No cambió ninguna frase ni ningún importe.
- Vale para las dos preguntas de cierre: la del taller («Quisieras visitarnos…»), que sigue siempre, y la del envío («…transferencia o en 3 cuotas?»), que es de la promo y **desde el 2/1 no sale más** (regla del 29/12). Avisado a Mateo, por si la quiere también después.
- Decisiones de Claude, avisadas a Mateo (las puede cambiar): si en ese mensaje el cliente preguntó además otra cosa, la respuesta va entre la cotización y la pregunta, que queda última. Con dos cotizaciones en el mismo turno, la pregunta va una sola vez.
- Lo que hace falta para seguir (el año de otro vehículo) y el aviso del pase a Candela siguen yendo después de la pregunta, como antes.
- Guion: paso 5 del recorrido. Copia anterior en `datos/guion-antes-de-la-pregunta-aparte-2026-12-31.md`.
- Código: `mensajes` en `precios/motor.py` (la pregunta es el último mensaje de la cotización), `es_la_pregunta` en `precios/promo.py` y `_la_pregunta_de_cierre_al_final` en `turno.py`. La descripción de `buscar_precio` y el aviso de la promo dicen que va aparte.
- Pruebas: `tests/test_f7_pregunta_aparte_31_12.py`; en las anteriores, la cotización con pregunta ahora son dos mensajes. **Sin probar con el modelo real ni por WhatsApp.**

## «apagar» y «activar» (24/12)

Pedido de Mateo: que los dueños puedan apagar y volver a prender el agente escribiéndole por WhatsApp, con una confirmación como la de «borrar».

- **Qué hace.** «apagar» deja al agente sin contestar a nadie, en todas las bandejas (WhatsApp y Messenger); «activar» lo vuelve a prender. Tiene que ser el mensaje entero, escrito (no audio ni con foto). También valen «desactivar», «prender» y «apagar el agente». Con el agente apagado no se contesta ni se guarda nada, tampoco «borrar»; lo único que se atiende es «activar».
- **Quién puede.** Solo los contactos de Chatwoot de `F7_DUENOS` (sin poner: 1, 2 y 3, que son Mateo, Melanie y Alan por WhatsApp). De cualquier otra persona, «apagar» es un mensaje común. El comando pasa aunque la charla del dueño tenga «humano», y no toca la etiqueta.
- **Confirmaciones** (las redactó Claude; Mateo las puede cambiar, `ACK_APAGAR` y `ACK_ACTIVAR` en `textos.py`): «Agente desactivado. No voy a responder ningún mensaje hasta que me escriban activar» y «Agente activado. Ya estoy respondiendo los mensajes otra vez».
- **Se guarda en la base** (tabla `f7_ajustes`): un reinicio o un despliegue no lo vuelve a prender. El `/salud` muestra `"activo": true` o `false`.
- **Avisado a Mateo:** lo que los clientes escriben con el agente apagado no queda en su memoria; al reactivarlo sigue cada charla desde lo último que él sabía. Una respuesta que el agente estaba pensando cuando llegó «apagar» no sale.
- Código: `comando_de_duenos` en `textos.py`, `comando_de_dueno` en `canal.py`, `apagado` y `ejecutar_comando` en `produccion.py`, y el enganche en `web/webhook.py`. Pruebas: `tests/test_f7_apagar_activar.py` (Chatwoot de mentira; falta verlo por WhatsApp).

## «activar» suma Messenger e Instagram (30/12)

Pedido de Mateo: los dueños prueban el agente por WhatsApp, con Messenger apagado, y cuando les parece bien mandan «activar» y empieza a atender a los clientes también ahí. Con la versión anterior «activar» confirmaba, pero Messenger seguía afuera porque `CHATWOOT_BANDEJA_ID` estaba en `1`.

- `CHATWOOT_BANDEJA_ID=1` son las bandejas que se atienden siempre. Las de `F7_BANDEJAS_AL_ACTIVAR` (sin poner: `4,5`, Messenger e Instagram) se suman recién cuando un dueño manda «activar», y siguen sumadas aunque el servidor se reinicie. «apagar» corta todo; el «activar» siguiente vuelve a prender todas. No hay que tocar variables.
- En la base (`f7_ajustes`) queda «apagado», «activo» (solo las de siempre) o «activo:4,5». Una bandeja que se agrega después espera su propio «activar».
- **Instagram se sumó el mismo 30/12, a pedido de Mateo.** Lo que manda el agente entra en los límites de Instagram: el texto más largo de las charlas guardadas pesa 531 bytes (el tope es 1.000) y el video más pesado, 7 MB (el tope es 25). Probado solo con Chatwoot de mentira: faltan los videos y el modelo real por Instagram. Si Instagram no informa la entrega de un video, lo que sigue espera unos 15 segundos.
- En el `/salud`, `bandeja` son las que se atienden en ese momento y `se_suman_al_activar`, las que esperan. Esa segunda no existía antes: sirve para saber desde afuera si esta versión ya está desplegada.
- Código: `sumar` en `canal.py`, `_tomar` y `ejecutar_comando` en `produccion.py`, `bandejas_al_activar` en `servidor.py`. Pruebas en `tests/test_f7_apagar_activar.py`; también se probó con el servidor real y un Chatwoot de mentira, pasando de la versión anterior a esta sobre la misma base.
- **Avisado a Mateo:** al sumarse Messenger, el agente también toma las charlas viejas que no tienen «humano» (unas 400 al 30/12) si el cliente vuelve a escribir, sin saber lo que ya hablaron con las personas.
- **Producción, 30/12:** en Chatwoot no entró nada entre las 20:03 del 29/12 y las 13:26 (la entrada web del servidor estaba caída; no se sabe por qué). A las 13:47 el servidor ya tenía el recorrido nuevo de fundas, con `CHATWOOT_BANDEJA_ID=1`. A las 13:50, a pedido de Mateo, Claude borró la memoria de las charlas de WhatsApp de los dueños (10, 13, 14 y 27) y prendió el agente.

## «Quiero información ¿Puedo chatear con alguien?» (25/12)

Pedido de Mateo: muchos clientes entran con «Hola! 👋 Quiero información ¿Puedo chatear con alguien?» (el mensaje que traen escrito los anuncios) y el agente los pasaba a Candela. La causa era la palabra «alguien», que marcaba el turno como pedido de persona. **Regla de Mateo (es guion): ese mensaje no pide una persona, pide información. El agente saluda como siempre y hace la pregunta del paso 1.**

- **Cuándo vale:** «puedo/podría chatear/hablar con alguien» junto a «información» o «info», o esa frase sola como primer mensaje de la charla (`pide_informacion` en `prompt.py`).
- **Sin nada más en el mensaje y sin producto nombrado:** contesta el código, sin el modelo: el saludo (si es el primer mensaje) y «Te gustaría recibir información de algun articulo en especial o quisieras conocer cuales son nuestros productos?». Si esa pregunta ya se había hecho, la lista de productos (`turno.py`).
- **Si el mensaje trae algo más** (un producto, una pregunta): contesta el modelo, sin la fase «candela» y con el aviso «PIDE INFORMACIÓN». Si igual pide el pase por «persona», no se hace (`SIN_PASE` en `herramientas.py`). Los demás motivos de pase siguen andando.
- **Sigue pasando a Candela:** «quiero hablar con una persona», «me pasás con un asesor», la frase junto a un reclamo, un pago o un turno, y «puedo hablar con alguien?» en medio de la charla sin la palabra «información». Esto último lo decidió Claude; avisado a Mateo.
- Guion: una oración en el punto 1 de «DECIDÍ EN ESTE ORDEN». Copia anterior en `datos/guion-antes-de-quiero-informacion-2026-12-25.md`.
- Pruebas: `tests/test_f7_quiero_informacion.py`. Probado solo con el modelo de mentira: falta verlo con el modelo real y por WhatsApp.

## Recorrido de fundas (29/12)

Pedido de Mateo del 29/12/2026: cambia el orden del guion de ventas de fundas. Lo explicó, contestó las dudas y aprobó el resumen antes de tocar nada. **Es guion; las frases van tal cual.** Hecho en el guion y en el código, probado con el modelo de mentira y, el mismo 29/12, contra el modelo real (ver «Prueba del recorrido como clientes», más abajo); **falta probarlo por WhatsApp**. Subido a GitHub el 29/12 a pedido de Mateo; el despliegue en Easypanel lo hace él.

El recorrido:

1. **Modelo.** Si falta: «Qué modelo de vehículo buscas proteger y renovar?».
2. **Envío o taller**, directo, con la pregunta de siempre. **Ya no van antes la presentación («Cada funda se realiza a medida y por encargo…») ni el video.**
3. **Si pide el precio sin elegir envío o taller:** la primera vez «Necesitaría saber si es para colocar en CABA o preferis la opción de envio, para enviarte las opciones disponibles»; la segunda, «El valor no cambia; la colocación y el envio es GRATIS»; de la tercera en adelante, otra vez la primera, las veces que haga falta («si el cliente insiste, nosotros también»). No cotiza ni pasa a Candela.
4. **Qué se le muestra antes de cotizar**, una sola vez:
   - en el taller, las dos opciones, figure o no su vehículo en la hoja TIPO TAPIZADO;
   - con envío, las dos si figura; si no figura, solo las fundas a medida. Si para saberlo hace falta el año, se pregunta antes.
5. **Las dos opciones:** «Tengo estas dos opciones para ofrecerte», «El diseño y color es a eleccion», el video comparativo y «Cual de las dos opciones se adapta mas a lo que estas buscando?». Después, la cotización de la que elija, **sin otro video**; si pide el precio de las dos, las dos. En el taller, si elige tipo tapizado y no hay medidas: «No contamos con las medidas de tu vehiculo, te invito a pasar por nuestro taller en CABA…», y el agente sigue atendiendo.
6. **Solo fundas a medida:** «Este es el tipo de funda que podemos confeccionar para tu vehiculo», el video nuevo de fundas a medida y «Quisieras elegir el diseño y color o simplemente saber su valor ?» (va siempre, aunque ya haya pedido el precio). Si quiere el valor, la cotización. Si quiere elegir, el mensaje del catálogo de WhatsApp (ver «Catálogo de WhatsApp en lugar de las fotos») y «Hay alguna de estas opciones que te haya gustado?»; cuando elige, la cotización. **El catálogo va en lugar de las seis fotos (cinco diseños y la carta de colores): Mateo lo cambió el mismo 29/12, después de ver el recorrido («en vez de enviar las fotos enviamos eso»).**
7. **Cotización.** Para el taller, la de fundas a medida o tipo tapizado cierra con «Quisieras visitarnos para conocer la calidad del trabajo que realizamos o preferís encargarlo por transferencia?», **también después de la promo**. Con envío no se lo invita al taller: mientras rige la promo (hasta el 1/1 inclusive) sigue «Quisieras aprovechar el valor en transferencia o en 3 cuotas?» y desde el 2/1 termina sin pregunta. Desde el 31/12 esa pregunta va en un mensaje aparte. Alfombras, cubrevolantes y el resto siguen sin pregunta de cierre.

No cambia: «retapizar» o «fundas tipo tapizado» de entrada siguen con la pregunta del paso 1 bis; preguntar la diferencia entre las dos fundas trae el video comparativo; los demás productos; y la respuesta a la pregunta de cierre (visitar: dirección, horario y link; encargar o elegir cómo pagar: Candela).

**El video nuevo** («fundas a medida video.mp4», que pasó Mateo) reemplaza al viejo en todos lados: `recursos/f7-media/MP02-fundas-a-medida-2026-12.mp4`. Sigue siendo la pieza MP02, con versión `2026-12-29.1`. El viejo se sacó de la carpeta (queda en el historial de git). No tiene copia en Drive: en el catálogo su fuente es `local`. La web de pruebas ahora toma las fotos y videos de `recursos/f7-media` del proyecto.

Dónde está:

- Guion: pasos 1 a 5 del recorrido. Copia anterior en `datos/guion-antes-del-recorrido-de-fundas-2026-12-29.md`.
- `src/agente/f7/fundas.py`: el recorrido. `compuerta` corre dentro de `buscar_precio` y decide si antes de cotizar toca mostrar un paso; el turno lo muestra al final (`_mostrar_el_paso` en `turno.py`). Lo que contesta una pregunta del recorrido lo resuelve el código sin el modelo: insistir con el precio, elegir una de las dos, querer el valor o los diseños, elegir un diseño. Las frases están en `textos.py`.
- El video de fundas que el modelo mande sin que el cliente lo pida no sale (`sin_material_no_pedido`); tampoco el aviso «te mando un video» (`anuncia_material` en `salida.py`).
- El catálogo y su pregunta: `_mostrar_los_disenos` en `turno.py` (contesta el código). Si en ese paso contesta el modelo (el cliente quiere elegir y además pregunta otra cosa), va su respuesta, el catálogo y la pregunta (`_pasar_el_catalogo`); si en ese turno ya salió una cotización, va sin la pregunta.
- `prompt.py`: los avisos del turno según el punto del recorrido (`avisos_del_recorrido_de_fundas`). Las descripciones de `buscar_precio` y `enviar_multimedia` cuentan el recorrido.
- `precios/motor.py`: la pregunta de cierre del taller (`cierra_con_la_del_taller`).
- Pruebas: `tests/test_f7_recorrido_de_fundas.py`. Se actualizaron las pruebas viejas que esperaban la presentación o la cotización directa.

Contra la planilla real (sin el modelo): con envío, Gol Trend, Etios, 208, Cronos y Amarok reciben las dos opciones; Ranger, Onix, EcoSport, Hilux, Corolla, Tracker y Polo Track, la pregunta del año (con la planilla de diciembre); Clio Mio, Uno, Corsa, Ka y Sandero, solo las fundas a medida (la cuenta completa, en «Verificación de las combinaciones»). **Kangoo, Duster, Fiorino y Partner están en la hoja TIPO TAPIZADO pero sin precio del juego completo: cuentan como que no figuran.**

Decisiones que tomó Claude, avisadas a Mateo (las puede cambiar):

- El recorrido vale también para quien dice «fundas a medida» y para quien pide el precio de las dos sin haber visto el video comparativo. Quien pidió «tipo tapizado» por su nombre sigue por el paso 1 bis y no pasa por las dos opciones. Quien ya vio el video comparativo no las recibe de nuevo.
- Tipo tapizado pedido por su nombre, con envío y sin medidas: se le muestran las fundas a medida; si insiste con tipo tapizado, pasa a Candela. Con envío, si tampoco hay medidas de fundas a medida, pasa a Candela (no se lo invita al taller).
- Después de las dos opciones, pedir el precio sin elegir cotiza las dos. Si quiere «las dos cosas» (elegir y el valor), va primero el catálogo. Si no le gusta ningún diseño, contesta el modelo.
- Las frases de insistencia valen solo para fundas. Si además del precio pregunta otra cosa, contesta el modelo y cierra con la frase. «El valor…» va con mayúscula inicial. Si después de una de esas frases contesta «la primera» o «la segunda», se le repite la pregunta de envío o taller.
- La pregunta de cierre del taller va también en el total «todo junto», con solo las delanteras y cuando hay otros productos en la misma cotización.
- La pregunta del año, en este paso, dice «…para las fundas».
- El video que el cliente ya tiene no se repite al mostrarle un paso. A quien dijo «el video ya lo vi, no me lo mandes» se le cotiza directo, sin las opciones.
- Con dos vehículos, si uno no figura en tipo tapizado, van solo las fundas a medida. Si la hoja TIPO TAPIZADO no se puede leer, con envío van solo las fundas a medida.
- Fuera de la promo, «cómo se abona en 2 partes» lo contesta el modelo (el texto fijo era de diciembre).

**Definido por Mateo el 31/12:** el catálogo va siempre que pregunten por los diseños o los colores, en cualquier momento de la charla, y las fotos no se mandan más.

## Prueba del recorrido como clientes (29/12)

Pedido de Mateo: una prueba de hasta USD 5 de todo lo retocado del guion, como clientes reales (mensajes cortos, con faltas, fuera de orden). 70 conversaciones (234 mensajes, a lo sumo USD 3,75) contra el modelo real (`claude-sonnet-5-5`, el de producción) y la planilla real, con `AgenteF7` directo (sin Chatwoot ni el camino de producción); 8 con el reloj en el 5/1/2027. 15 fallaron, se corrigieron y se repitieron con los mismos mensajes. Resultado final: 39 bien, 16 para mejorar, 0 con errores. Todos los importes coinciden con la planilla. Transcripciones con su veredicto en `datos/prueba-recorrido-2026-12-29.json`; página: https://claude.ai/artifact/AzesBwqWCuRp5VcqcamXBi. Pruebas en `tests/test_f7_prueba_29_12.py`. Subido a GitHub el 29/12 a pedido de Mateo; el despliegue en Easypanel lo hace él.

- **Anduvo bien:** la pregunta de envío o taller directa; las dos opciones o solo las fundas a medida según la planilla, también con el envío o el taller dichos en el primer mensaje; la pregunta del año (Hilux); las dos frases de insistencia; el catálogo y su pregunta; las cotizaciones de diciembre y de enero con su pregunta de cierre; «y el envío?»; las cuotas; visitar el taller; encargar o pagar pasa a Candela; el mensaje del anuncio; motos; el paso 1 bis; garantía y plazos; el combo «todo junto»; alfombras y cubrevolante.
- **Fallas que aparecieron y se corrigieron ese día** (todas repetidas con el modelo real):
  - **Notas internas del modelo al cliente** («Hay modelo (Hilux) pero falta la modalidad», «Pregunto solo eso»). `sin_notas_internas` en `salida.py` saca las oraciones sin pregunta que hablan del flujo («modalidad», «el cliente ya…», «corresponde la pregunta…», nombres de herramientas). Las frases del guion no se tocan.
  - **El precio pedido en el primer mensaje.** «hola cuanto salen las fundas para un etios» volvía a preguntar el vehículo, juntaba esa pregunta con la de envío o taller o pasaba a Candela (4 de 5). Ahora lo dice la acción final del prompt del turno (`ACCION_FINAL_FUNDAS_SIN_MODALIDAD` en `prompt.py`), `sin_pregunta_del_vehiculo_de_mas` saca la pregunta del vehículo si va junto a la de modalidad y `preguntas_despegadas` separa dos preguntas pegadas. Al repetir, 7 de 7.
  - **Pases a Candela de más.** `derivar_humano` con `revision_especial` no se hace, una vez por turno, si el flujo ya va a mostrar un paso del recorrido, si el cliente solo pidió el precio de las fundas sin elegir envío o taller, o si en ese turno salió una cotización completa y el cliente no preguntó otra cosa (`ejecutar_derivacion` y `_solo_cotizo` en `herramientas.py`; `pase_frenado` y `solo_pide_precio_de_fundas` en `ContextoTurno`). Si el modelo insiste en el mismo turno, tampoco se hace, salvo que el cliente haya contado que sus butacas son de otro vehículo o haya preguntado otra cosa (cambio de la verificación de las combinaciones, más abajo). Los demás motivos (persona, pago, turno) no cambian. Casos: «colocacion en caba», «y las otras cuanto salen?», «cuanto queda en efectivo?».
  - **Envío o taller ya elegidos.** Con la elección dicha como pregunta («me lo mandan a salta?»), el modelo contestaba «Si, hacemos envios a Salta…» y no seguía; «el valor nomas» recibía la frase de insistencia. `ACCION_FINAL_FUNDAS_CON_MODALIDAD` en `prompt.py`.
  - **Dos vehículos.** «la primera para los dos» cotizaba las dos fundas: «para los dos» no es «las dos opciones» (`_RX_PARA_LOS_DOS` en `fundas.py`).
  - **Quien no quiere videos.** «no me mandes videos q no tengo datos» recibía el video comparativo (`_RX_NO_QUIERE_MATERIAL` en `turno.py`). Se le cotiza directo, como estaba decidido.
  - **Tipo tapizado sin medidas, en el taller.** Después de la invitación, «y las otras cuanto salen?» cotizaba las dos y pasaba a Candela. Ahora son las fundas a medida (`eleccion_de_las_dos(texto, antes)` en `fundas.py`; el turno recuerda lo elegido en `recorrido["elegida"]`).
  - **«corsa clasic».** Mal escrito ofrecía «Polo Clasic o Corsa - Corsa Wagon?» y la charla daba vueltas; bien escrito ya iba al Corsa. La regla de «Fiesta Kinetic» (15/12) vale ahora también entre marcas distintas: si la palabra de más es la versión de una fila que empieza con un modelo que el cliente no nombró, el vehículo es el que sí nombró (`por_la_ultima_palabra` en `vehiculos.py`). Dos resguardos: la palabra tiene que ser una versión (otra fila de la misma marca empieza igual y no la trae: POLO CLASIC junto a POLO TRACK; «Grand vitara» o «Daily / eDaily» no) y lo que nombró tiene que ser un solo modelo. «Corolla Cross», «Partner Berlingo» y «gol y vitara» siguen con la lista. Comparado con el buscador anterior sobre las dos planillas reales, todas las hojas: 29.064 consultas, cambian 576, todas de «lista» a «el vehículo que nombró»; de los nombres de vehículo de las pruebas guardadas en `datos/`, solo «Corsa Clasic».
- **Visto y sin tocar, esperan a Mateo:**
  - «me las mandan por correo?» no cuenta como elegir envío: contesta «Si, hacemos envios a Mendoza y a todo el pais» y espera (regla del 20/11).
  - «cual me recomendas?» y «cual es mejor?» después de las dos opciones los contesta el modelo con sus palabras; «que diferencia hay entre las dos?» con el video ya mandado solo repite la pregunta.
  - «como se abona?»: en diciembre contesta el modelo con sus palabras; en enero pasa a Candela sin respuesta.
  - «cuanto tarda en llegar?»: el plazo de confección y «El tiempo de envío a Córdoba lo confirma Candela», sin pasar (punto abierto del 17/12).
  - Tipo tapizado elegido con envío para un vehículo que no figura (Vento 2015): se le muestran las fundas a medida sin explicación; si insiste, pasa a Candela (decisión de Claude del 29/12).
  - Pasan a Candela sin respuesta: Saveiro cabina simple con envío y «hacen factura A?». (Acá decía también Chery Tiggo, por no estar en la lista: era un error, está y ya se cotiza.) Reparar el cuero queda sin siguiente paso; en tapicería pregunta «5 plazas o 2 plazas o butaca y butacón?».
  - Solo delanteras sale con el texto de siempre. «Cuanto queda en efectivo?» reenvía la cotización entera.
  - La lista que queda entre dos vehículos muestra el rótulo de la planilla («Corsa - Corsa Wagon»).
  - El `.env` local tiene mal escrito el nombre del modelo (`MODELO_CLAUDE`); la campaña lo forzó por variable de entorno. No se tocó.

## Verificación de las combinaciones (29/12)

Mateo preguntó si el agente respeta el guion nuevo: si primero pregunta lo del envío y si se comporta bien haya o no medidas, elija envío o colocación, «todas las variables». Se midió contra lo que él definió ese día:

| | Figura en TIPO TAPIZADO | No figura |
|---|---|---|
| **Taller** | Las dos opciones; cotiza la que elija | Las dos opciones; a medida, cotiza; tipo tapizado, lo invita a tomar las medidas y el agente sigue |
| **Envío** | Las dos opciones; cotiza la que elija (si hace falta el año, se pregunta antes) | Solo las fundas a medida |

Cómo se probó: los 214 autos de la planilla por el recorrido entero sin el modelo (diciembre y enero), con años, cambios de idea y dos autos; los importes contra la hoja; y 20 conversaciones con el modelo real (W01 a W20, 58 mensajes; la campaña entera quedó en USD 4,72 de los 5). Las 20 se sumaron al mismo archivo de `datos/` y a la misma página de la campaña (90 conversaciones: 54 bien, 15 para mejorar, 21 que fallaron y se corrigieron). Con la planilla de diciembre: **envío**, 15 autos reciben las dos opciones, 25 la pregunta del año, 172 solo las fundas a medida; **taller**, 209 las dos opciones y 3 la pregunta del año (RAV 4, SW4 y Voyage: el precio de las fundas a medida cambia con el año). Fiorino y Caddy pasan a Candela (la planilla tiene solo dos butacas). Ningún importe difiere de la hoja. Pruebas en `tests/test_f7_combinaciones_29_12.py`; en total, 2.568 en verde.

**Desvíos que aparecieron y se corrigieron ese día:**

- **El primer paso lo contesta el código.** «Que tal, fundas para chery tiggo», tres veces con el modelo real: dos con texto de más y una pasó a Candela. Si el mensaje trae solo las fundas y un vehículo de la lista (también cuando el vehículo llega después), la pregunta de envío o taller sale sin el modelo: 205 de los 214 autos. `solo_nombra_el_vehiculo` en `fundas.py` (las palabras que no agregan nada están en `_DE_UN_PEDIDO`) y `solo_nombra_vehiculos` en `precios/vehiculos.py`. Los modelos tienen que estar escritos como en la planilla: por parecido, «empresa» era un Impreza y «moto» un Mito. Con cualquier otra cosa en el mensaje contesta el modelo, como antes.
- **Taller y tipo tapizado, con el modelo en la lista pero no su año** (Ranger 2012) **o sin importe del juego completo** (Partner, Duster, Kangoo): pasaba a Candela. Ahora va la invitación a tomar las medidas (`sin_medidas` en `resolver`, `precios/motor.py`). Reemplaza, solo en tipo tapizado, la regla del 1/12 de pasar a Candela un año anterior a todas las filas.
- **Envío y un modelo que figura solo desde cierto año** (Ranger, Onix, EcoSport): mostraba las dos sin saber. Ahora pregunta el año.
- **Autos parecidos.** Gol y Gol Country tomaban las medidas de Gol Trend; Sharan, Polo Classic y Range Rover, las de otro. En TIPO TAPIZADO se usa la hoja de fundas a medida para saber qué vehículo es (`del_mismo_vehiculo`).
- **Un número suelto no es el vehículo.** «MG 3» tomaba el precio del Focus 3 y «MG 5», el de un Audi (`buscar`).
- **Chery Tiggo:** «TIGGO 3» está sin importes y «TIGGO 3 - 5» con importes. La fila vacía cede ante la que tiene precio.
- **Pasa de envío a taller** después de ver solo las fundas a medida: ahora recibe las dos opciones (`faltan_las_dos`).
- **Cambia de idea** («uh no puedo ir, me las mandás?», «mejor las coloco ahí»): se lee en los dos sentidos (`cambio_de_idea` en `modalidad.py`). También «me las podés mandar?» y «soy de capital, voy» como respuesta a la pregunta.
- **«Colocadas» en un Corsa** terminó en Candela sin ver las opciones, porque el modelo pidió el pase dos veces (`_sin_pase` y `_puede_haber_motivo` en `herramientas.py`).
- **«Me da igual», «no sé todavía»** a la pregunta de envío o taller: quedaba en silencio. Ahora va la frase de insistencia que toca (`no_se_decide`).
- **«Perdón, ya me dijiste el modelo. Seguimos:»** ya no le llega al cliente (`salida.py`).

**Sin definir, avisado a Mateo:**

- Si en tipo tapizado comparten medidas: Grand Siena y Siena; Palio Weekend, Palio Adventure y Palio; Onix Joy y Onix; 208 GT y 208; Focus 2, Focus 3 y Focus; EcoSport Kinetic y EcoSport. Hoy se tratan como el mismo auto.
- «Me las mandan por correo a Mendoza?» en el primer mensaje contesta «Si, hacemos envios a Mendoza y a todo el pais» y no hace la pregunta de envío o taller (regla del 20/11). Es el único comienzo donde esa pregunta no sale enseguida.
- Un auto que no está en ninguna lista: en el taller recibe la invitación directa, sin las dos opciones (MG 3); con envío pasa a Candela (Tiggo 4).

## Cambio entre envío y taller (30/12)

Mateo pidió ver «un par de conversaciones» simuladas con el guion nuevo: 5 charlas (26 mensajes, USD 0,22) contra el modelo real (`claude-sonnet-5-5`) y la planilla de diciembre, con `AgenteF7` directo. Cuatro bien. En la quinta (Hilux con envío) el cliente vio las dos opciones, escribió «sabes que mejor las coloco ahi, justo viajo a buenos aires» y no recibió nada. Mateo pidió corregirlo y subirlo a GitHub; el despliegue en Easypanel lo hace él. Transcripciones en `datos/simulacion-2026-12-30.json`.

- **Por qué pasaba:** el modelo repetía bien la pregunta de las dos opciones, pero el mismo mensaje no sale dos veces en 90 segundos (regla del 25/11). En los dos sentidos, si el cliente contestaba rápido y sin preguntar nada.
- **Ahora lo contesta el código, sin el modelo** (`cambio_la_modalidad` en `turno.py`), si el mensaje no trae otra cosa (`solo_cambia_la_modalidad` en `fundas.py`):
  - ya vio las dos opciones: va otra vez «Cual de las dos opciones se adapta mas a lo que estas buscando?» y la cotización sale con la modalidad nueva;
  - pasó al envío y su vehículo no figura en TIPO TAPIZADO: ve solo las fundas a medida (`sin_medidas_para_enviar`). Si depende del año, se le pregunta cuando elige tipo tapizado;
  - con envío se le había preguntado el año y pasó al taller: ve las dos opciones, sin tener que decirlo.
- Si el mensaje trae otra cosa (un día, otro producto, «te aviso»), contesta el modelo, y su respuesta sale aunque repita la anterior.
- **Formas de decirlo** (`modalidad.py`): «prefiero ir al taller», «voy a ir yo mejor», «no mejor en el taller», «prefiero el envio» o «no mejor mandamelas» no se reconocían y la charla seguía con la modalidad anterior, también en la cotización. De 67 frases probadas se leían 47; ahora, 66 (queda afuera «mejor voy a colocarlas», que puede ser que las coloca el cliente). En los 502 mensajes distintos de las charlas guardadas no cambió ninguna lectura.
- No cambia ninguna frase del guion. Pruebas en `tests/test_f7_combinaciones_29_12.py`; en total, 2.625 en verde. La charla de la Hilux se repitió con la planilla real y las respuestas que había dado el modelo; después de la corrección no se volvió a llamar al modelo real.

## Reglas del negocio (vienen del proyecto en n8n y siguen valiendo)

- **El guion es contrato.** No cambiar el guion sin aprobación explícita de Mateo: frases, orden, requisitos, contenido, cierres y motivos de pase son contrato. El agente nuevo replica el comportamiento actual. Los extras del kit quedan apagados hasta que Mateo decida: tope diario, mails de aviso, leer fotos, visto azul y elegir la cantidad de globos.
- **Fuentes:**
  - Prompt: `referencia-f7/prompt/SYSTEM_PROMPT_F7_V1.md` con `referencia-f7/logica/prompt-f7/ensamblar.mjs` (v9.4).
  - Contratos de las herramientas: `referencia-f7/logica/precios/descripcion.mjs`, `referencia-f7/logica/derivacion/descripcion.mjs` y `referencia-f7/prompt/ENVIAR_MULTIMEDIA_F7.md`.
- **Precios:**
  - Solo desde la planilla oficial (https://docs.google.com/spreadsheets/d/1dl7hNofQp8v57h1Veodd3XqFctJxAvgAA2qXVtnE1ZU/edit); hasta el 1/1/2027 inclusive, desde la de diciembre (ver «Promo de diciembre»). No usar precios históricos ni escribir importes en el código.
  - Medios de pago: la transferencia va primero, sin preguntar el medio. El efectivo, con su columna, solo en CABA. Las cuotas tienen el mismo total que la transferencia; nunca POSNET.
  - La cotización sale natural, en un mensaje, desde la herramienta, sin duplicar.
  - No exigir el año por rutina. Sin pies de foto, sin asteriscos ni Markdown, sin avisos de envío o medidas pendientes.
  - «Todo junto» requiere combo completo, no compra confirmada.
  - **Cabina (30/11, pedido de Mateo, conversación 27):** si el cliente no dice «cabina simple», se cotiza como doble cabina, en todas las hojas. Reemplaza la regla del 20/11 que ofrecía todas las variantes con los rótulos de la planilla. La fila que no nombra la cabina cuenta como doble, porque la planilla solo aclara la simple. Si quedan variantes del mismo modelo con el mismo precio (HILUX CABINA DOBLE - 2005/2015 y HILUX 2026), se cotiza sin preguntar; si el precio cambia con el año, se pregunta el año, sin la lista. Si de ese modelo solo hay cabina simple (alfombra de Saveiro), o el cliente nombró las dos cabinas, sigue como antes. Está en `resolver()` de `precios/motor.py` (`supone_doble`).
  - **Varias opciones del mismo modelo (1/12, pedido de Mateo, conversación 14):** con «fundas para 208» el agente preguntó «¿cuál de estas opciones corresponde a tu vehículo: 208 GT o 208?» y, en alfombras, ofreció las dos generaciones con el rótulo de la planilla. Regla, para todos los productos: **no se ofrece la lista; lo único que se pregunta es el año**, y con el año se cotiza la fila que arranca en ese año o antes (ejemplo de Mateo: con «Tracker 2020» y «Tracker 2010», una Tracker 2017 es la de 2010). Está en `resolver()` de `precios/motor.py`:
    - «Vale de ese año en adelante» ahora rige en todas las hojas (`rangos_de`): una fila con un año suelto cubre hasta el año anterior al de la fila siguiente. «2005/2015» y «2015/6» son años sueltos. Los rangos escritos («2017-2019», «hasta 2015») no se estiran. Entre dos filas que cubren el año gana la que arrancó último (KANGOO 2015 + frente a KANGOO HASTA 2015). Un año anterior a todas sigue pasando a Candela. Al cliente se le nombra el vehículo con su año.
    - Si todas las opciones valen lo mismo, se cotiza sin preguntar, nombrando el vehículo como lo pidió el cliente (alfombra del 208).
    - Lo que el año no distingue porque la planilla no trae años («208» y «208 GT», «FOCUS», «FOCUS 2» y «FOCUS 3») se cotiza por la fila que el cliente nombró tal cual (`sobrantes` en `vehiculos.py`); si ninguna lo es, pasa a Candela. **Avisado a Mateo:** un Focus 2016 se cotiza como «FOCUS»; para que decida el año, esas filas necesitan años en la planilla.
    - «ALTERNATIVAS 13+» en un rótulo es otro año desde el que vale la fila, no una descripción ambigua, y no se le muestra al cliente.
    - Sigue la lista solo cuando son dos vehículos distintos (funda de baúl «Corolla Cross»: «Corolla G12 o T-Cross?»), que se reconoce porque cada fila explica una palabra distinta (`palabras_explicadas`). Otro vehículo que comparte una palabra no es una variante («Raptor» no es «Ford F-150 Raptor», `nombra_la_cabeza`).
    - Probado sin el modelo real, sobre la planilla oficial y con el modelo de mentira. Falta verlo con el modelo real y por WhatsApp.
  - **Búsqueda del vehículo:** desde el 16/11 la hace `src/agente/f7/precios/vehiculos.py`, a pedido de Mateo. Tolera cómo escribe la gente por WhatsApp. Nunca elige otro vehículo: ante la duda ofrece opciones, y si no hay nada parecido pide el modelo de nuevo. El resto del motor (años, variantes, precio) sigue siendo el port de n8n.
- **Retapizar o tipo tapizado:** regla del 20/11, a pedido de Mateo. Está en el paso «1 bis» del recorrido del prompt, con las tres frases literales que dio él.
  - Ante «retapizar» o «fundas tipo tapizado», el agente pregunta primero si quiere cambiar el tapizado o cubrirlo con fundas.
  - La tapicería se hace solo en el taller de CABA: no se pregunta «envío o taller». Se pregunta si puede acercarse, con la dirección y el link. Si no puede, se ofrecen las fundas a medida.
  - `buscar_precio` cotiza la tapicería sola siempre para el taller (`_solo_tapiceria` en `src/agente/f7/precios/herramienta.py`).
- **«Fundas» sin más son fundas a medida:** regla del 21/11, dictada por Mateo probando por WhatsApp. **Desde el 29/12 el recorrido es otro (ver «Recorrido de fundas»):** ya no van la presentación ni su video antes de la modalidad, y las dos opciones se las muestra el flujo después de elegir envío o taller. Lo que sigue es cómo se llegó hasta ahí. Con «Hola precio» y después «Fundas para etios» el agente mandó el video comparativo y preguntó «Cual de las dos opciones se adapta mas a lo que estas buscando?». El guion decía que «fundas» genérico no elegía fundas a medida y que se compararan las dos.
  - Ahora, si el cliente dice solo «funda» o «fundas», el agente sigue el recorrido de fundas a medida (presentación con su video, modalidad, precio). El video comparativo, esa pregunta y la cotización de tipo tapizado entran solo si el cliente nombra tapizado o tapicería, pregunta la diferencia o pide ver otras opciones o todos los productos.
  - Dónde está: paso 1 del recorrido del guion; las descripciones de `enviar_multimedia` y `buscar_precio`; el aviso «FUNDAS A MEDIDA» del turno (`interesa_comparar` y `nombra_fundas` en `prompt.py`); y una red por si el modelo igual lo pide (`_regla_de_comparacion` en `multimedia/herramienta.py`, `_sin_tipo_tapizado_no_pedido` en `precios/herramienta.py`, `sin_pregunta_de_comparacion` en `salida.py`), gobernada por `ContextoTurno.comparacion_permitida`.
  - El guion anterior quedó en `datos/guion-antes-del-cambio-de-fundas-2026-11-21.md`. Probado solo con el modelo de mentira: falta verlo con el modelo real.
- **Correcciones del 20/11 (campaña de pruebas):** Mateo pidió corregir solo lo marcado «Error» en el informe de la campaña; lo de «Para mejorar» no se tocó. Después se re-probaron contra el modelo real las 14 conversaciones que fallaban. Las transcripciones quedaron en `datos/reprueba-2026-11-20.json` (git lo ignora).
  - **Envío o taller** (`src/agente/f7/modalidad.py`): reconoce la elección dicha de forma natural («lo coloco ahí en el taller», «ya te dije, con envío», «quisiera colocarlo en CABA») y cuando el cliente pide el precio de una sola opción («cuánto sale con envío?»). Una pregunta posterior ya no borra lo confirmado. Sigue sin ser elección preguntar si hacen envíos, cuánto sale o tarda el envío, o vivir lejos: es regla del guion.
  - **Precios** (`src/agente/f7/precios/`): el año decide la variante, no se elige una cabina que el cliente no nombró y la opción elegida se reconoce por su nombre («208»). Si la planilla no cubre el año o la configuración, si no hay precio o si habría que repetir la misma aclaración, la conversación pasa sola a Candela con lo que sí se pudo cotizar, en vez de mandar un texto de sistema. La misma cotización no se manda dos veces, salvo que el turno fuera a quedar en silencio. Techo, paneles y relleno se consultan como «otros», no como tapicería de butacas.
  - **Control de salida** (`src/agente/f7/salida.py`): lo que el modelo le contesta al cliente sale junto con la cotización o la aclaración; antes se descartaba. `corregir_frases` deja la pregunta de modalidad con la frase literal («colocarlo», no «retirarlo») y quita avisos como «el video ya quedó enviado».
  - **Prompt** (`prompts/f7/SYSTEM_PROMPT_F7_V1.md`): cinco líneas de resguardo, sin frases nuevas para el cliente. Mateo todavía tiene que confirmarlas o redactarlas:
    - butacas que no son las originales del vehículo pasan a Candela;
    - el material no se define ni se compara, y no se recomienda envío o taller;
    - «fundas tipo tapizado» también dispara la pregunta del paso 1 bis (además lo avisa el turno: `pregunta_tapizado_pendiente`);
    - con una aclaración de precios en el turno, se contesta también la otra pregunta del cliente;
    - el plazo de espuma y de otros trabajos de taller no está definido: no se estima.
  - **Rótulos de la planilla que hoy mandan a Candela:** Suran (solo 2009 y 2017-2019), Hilux (2005/2015, 2026 y cabina simple; tipo tapizado 2017 y 2013), SW4 (solo 2010), Saveiro (sin cabina simple), Partner de 3 asientos, alfombra trasera sola y tapizado de techo. «2005/2015» se lee como dos años sueltos, no como rango. **Desde el 1/12 un año suelto vale de ese año en adelante en todas las hojas**, así que Suran, Hilux y SW4 de años intermedios ya se cotizan; a Candela va lo anterior al primer año publicado.
  - **Visto y sin tocar:** si el cliente pide que le repitan un precio, el modelo pasa a Candela en vez de volver a consultar. Dos textos de la herramienta suenan a sistema («Confirmá el año del vehículo para esta variante publicada…», «No encontré ese modelo o producto en la lista consultada»).
- **Campaña de multimedia del 21/11:** 35 conversaciones contra el modelo real para ver si manda las fotos y los videos correctos (7 escenarios por cada producto con material y 7 con productos que no tienen). Informe: https://claude.ai/artifact/JMn8cyf7ZVFh4mcfNkiXXU. Transcripciones en `datos/prueba-multimedia-2026-11-21.json`.
  - **Corregido ese día:** la corrección del 20/11 dejaba pasar relleno del modelo junto a la cotización («No tengo nada más para agregar por ahora»). Ahora lo que el modelo escribe al lado de `buscar_precio` sale solo si el cliente preguntó otra cosa además del precio (`_pregunto_otra_cosa` en `src/agente/f7/salida.py`).
  - **Decisiones de Mateo del 21/11 (son guion):** (1) si piden fotos de un producto se manda el video directamente; nunca se dice «no tengo fotos» ni «te paso un video». (2) Si preguntan la diferencia entre las dos fundas va el video comparativo y después solo «Cual de las dos opciones se adapta mas a lo que estas buscando?».
  - **Corregido el 21/11 y re-probado** con los mismos 35 escenarios (99 mensajes): de 19 con errores a 0, quedan 2 «para mejorar». Informe: https://claude.ai/artifact/W7WzfEJyPLxNKionYvUjnM. Transcripciones en `datos/reprueba-multimedia-2026-11-21.json`.
    - Fotos pedidas: lo resuelve `enviar_multimedia` (`_regla_de_fotos` en `src/agente/f7/multimedia/herramienta.py`). Manda el video; si ya lo tiene, va el mensaje del catálogo (desde el 31/12; antes iban las fotos de diseños y la carta de colores). `sin_negar_fotos` (`src/agente/f7/salida.py`) borra del texto final cualquier «no tengo fotos».
    - Antes de la primera cotización el código manda el material del producto (`_material_antes_de_cotizar` en `src/agente/f7/turno.py`): tipo tapizado, alfombras y cubrevolante. La presentación de fundas a medida con su video ya no va desde el 29/12 (ver «Recorrido de fundas»). No sale si el cliente ya lo vio o pidió que no se lo manden.
    - El aviso del paso 1 bis no salta si pregunta la diferencia entre las fundas, si ya dijo que van por encima o si ya vio el comparativo. El pedido de fotos o video que quedó pendiente por esa pregunta sale cuando la contesta, del producto pedido.
    - Reenvío: `pedido_de_material` (`src/agente/f7/prompt.py`) reconoce «me lo pasás de nuevo» o «no me cargó», y el prompt del turno le dice al modelo cuál fue el último material mandado (las filas de `multimedia_registrada` llevan `lote`). Nombrar un video sin pedirlo no lo reenvía (`reenvio_solo_marcado`).
    - La descripción de `enviar_multimedia` termina con la lista «MATERIAL QUE EXISTE», armada del catálogo, para que el modelo sepa qué piezas hay.
  - **Espera definición de Mateo:** si el cliente pide un video que ya recibió sin decir «de nuevo», hoy el agente le contesta que se fije más arriba y no lo repite.
- **Prueba de «romper el flujo» del 21/11:** 54 conversaciones (165 mensajes) contra el modelo real buscando errores dentro de lo que el agente debe responder. 27 con errores, 9 para mejorar, 18 bien. Informe: https://claude.ai/artifact/8w9N83F2vk9wTiWKvFBNKx. Transcripciones en `datos/prueba-romper-flujo-2026-11-21.json`.
  - **Corregido el 21/11 (pedido de Mateo) y re-probado contra el modelo real** con 26 conversaciones (49 mensajes, USD 1,08): 21 de las que habían fallado, con sus mismos mensajes, y 5 de control. Todo lo corregido respondió bien. La re-prueba mostró dos cosas más, corregidas en el momento: ante «tenés fotos de las fundas a medida?» pedía el modelo del auto antes de mandar el video (una frase nueva del guion; ajustada), y «las fundas del Gol las coloco en el taller» no se reconocía como taller. Transcripciones en `datos/reprueba-romper-flujo-2026-11-21.json`. No se repitieron los casos que quedaron sin tocar ni los que son solo de código (Corolla partido en globos, dos preguntas juntas).
    - Envío o taller (`src/agente/f7/modalidad.py`): reconoce el envío nombrado al final de un pedido («fundas para Sandero con envío a Posadas», «todo por envío entonces»), los pedidos directos («Me las mandás a Paraná?», «mandamelas a Tandil», «y con envío?», «es para colocar en el taller», «lo quiero colocado»), el precio de un escenario («cuánto sale si lo coloco en el taller», «y si voy al taller?») y «embio/enbio». Sobre los 557 mensajes grabados cambian solo los 12 que estaban mal.
    - Trabajos solo de taller: techo, paneles, relleno y espuma se cotizan para el taller sin preguntar la modalidad (`solo_taller` en `precios/motor.py`); con envío elegido contestan que son presenciales.
    - Aclaraciones de modelo (`precios/`): «ecosport kinetic/kinetik» va a ECO KINECTIC; la cabina que escribe el cliente vale aunque el modelo no la pase (`ContextoTurno.texto_cliente`); «Unidad» no cuenta como configuración; lo que no está en una lista corta (alfombras, funda de baúl, techo) pasa a Candela sin texto de sistema; tipo tapizado sin tarifa para ese auto usa «No contamos con las medidas…» y no «Creo que tuviste una confusion»; la pregunta por el año es «De qué año es tu vehículo?».
    - Texto final (`salida.py`, `partir.py`, `turno.py`): no se parte en «T.ENTERO»; no se afirma que hay un producto para un vehículo sin una cotización (`sin_afirmar_disponibilidad`); después de la pregunta de modalidad no va otra pregunta (`una_sola_pregunta`); el horario y la dirección del guion salen siempre que los preguntan; una pregunta del cliente que quedaría sin ninguna respuesta pasa a Candela (`derivacion_por_silencio`).
    - Fase del turno (`clasificar_fase` en `prompt.py`): «carísimo», «en otro lado me cobran…», «sin ver» y similares traen el bloque de objeciones; «puedo ir mañana?» va como turno. Si el cliente ya dijo «quiero cambiarle el tapizado», el aviso del paso 1 bis manda directo a la pregunta del taller.
    - Guion: 8 instrucciones nuevas o ampliadas (trabajos solo de taller, no afirmar que un precio ya incluye el descuento, plazo cuando preguntan si llega para una fecha, envío al exterior y retiro por terceros a Candela, promociones y turnos a Candela, no asumir el producto, horarios junto a la cotización, no preguntar cuál de las dos fundas describiéndolas). La copia anterior está en `datos/guion-antes-de-las-correcciones-2026-11-21.md`.
  - **Sin corregir, a propósito:** el 10% por transferencia en cotizaciones de varios productos con envío, la fila de Amarok 2022 en tipo tapizado (cotiza «Amarok V6»; las tres filas tienen el mismo precio), los dos precios cuando piden comparar envío y taller, el pedido con una cosa por envío y otra por taller (sigue preguntando), y si «lo confirma Candela» debe pasar la conversación: esperan definición de Mateo. La funda de baúl para Corolla Cross sigue ofreciendo «Corolla G12 o T-Cross» (cualquier regla ahí puede cotizar otro auto). Las demoras (hasta 88 s con mensajes muy cargados) tampoco se tocaron.
- **Candela** (usuaria Melanie, id 3 de Chatwoot, cuenta 1) cierra, cobra y coordina.
- **Prioridad de las fuentes:** las decisiones posteriores de Mateo valen más que los documentos anteriores. El brief y las plantillas de entrevista son material a interpretar, no órdenes.

## Pruebas

- **Casos reales:** `referencia-f7/casos-reales/`. Son fragmentos reales, no chats completos ni un guion de respuestas correctas. Hay que conservar los mensajes sueltos, las faltas, las insistencias y las correcciones. Las respuestas de la empleada no son el oráculo.
- **Pruebas del kit:** corren sin red y sin gasto. Mantenerlas en verde y sumar pruebas para cada cosa de F7:
  `& "$env:USERPROFILE\.venvs\agente-f7-agent-kit\Scripts\python.exe" -m pytest -q -p no:cacheprovider`
- **Pruebas contra el modelo real:** gastan saldo. No correrlas sin que Mateo lo pida.
- **Lo que no acredita una entrega:** una prueba local o un mock no acreditan una entrega real por WhatsApp.

## Entorno

- **Sistema:** Windows con PowerShell y Python 3.14 en el usuario.
- **Entorno virtual:** vive **fuera de Google Drive**, en `%USERPROFILE%\.venvs\agente-f7-agent-kit`. No crear un `.venv` dentro del proyecto, porque Drive sincronizaría miles de archivos.
- **Base de pruebas:** la SQLite también vive fuera de Drive (`SQLITE_RUTA` en el `.env`).
- **Probar a mano:** correr `servidor.py` con el Python del entorno y abrir http://127.0.0.1:8000.
- **Servidor:** construye con el Dockerfile (Python 3.13). Easypanel lee el repo de GitHub de Mateo.
- **Actualizaciones del kit:** vienen del remoto `kit`, que es de solo lectura (el push está bloqueado a propósito). Se traen con `git fetch kit` y se revisan antes de mezclar.

## Permisos y seguridad

- **Claves:** solo en `.env` (git lo ignora) o en las variables de Easypanel. Nunca en docs, commits, CLAUDE.md ni chats. No imprimir valores del `.env`.
- **Git:** no hacer commit ni push salvo pedido de Mateo.
- **Reservado a Mateo:**
  - cambiar webhooks de Chatwoot;
  - prender o apagar flujos de n8n;
  - crear o borrar servicios en Easypanel;
  - hacer pruebas reales desde su WhatsApp.
- **Clientes:** no mandarles mensajes para probar.
- **Cuenta 1 de Chatwoot:** Chatwoot le avisa a un solo agente por vez. Si quedan activos el webhook de n8n y el de este agente, contestan los dos. El agente genérico del kit no filtra por bandeja; el de F7 (`AGENTE=f7`) atiende solo la que dice `CHATWOOT_BANDEJA_ID`.
- **Skill quitada:** se sacó a propósito la skill «actualizar-agente-whatsapp» del kit. Era para agentes en n8n, se dispara con «actualizá el agente» y toma sola la clave de n8n del `.mcp.json` de la carpeta. No volver a traerla.
- **Proyecto viejo:** el de n8n está en `../Agente f7 completo`. Desde acá se consulta, no se modifica.
