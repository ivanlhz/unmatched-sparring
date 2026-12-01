# Planes de partida

Resumen del vídeo [«PLANES DE PARTIDA | Unmatched»](https://www.youtube.com/watch?v=g44TIiTLpkk), del canal *No Exhaustion Damage* (77 min), cruzado con los 41 héroes que juega el bot. Sirve para dos cosas: entender cómo quiere ganar cada héroe y montar el banco de pruebas de la IA por tipo de rival.

Todo lo de abajo está parafraseado a partir de los subtítulos automáticos del vídeo, traducidos al inglés. Varios nombres salen mal transcritos ("Siri" por Ciri, "Electra" por Elektra, "Beard" por Blackbeard). Donde la identificación es dudosa lo indico.

## 1. Los cuatro planes

Cómo quiere ganar un héroe en general. Casi todos caen sobre una línea que va de un extremo a otro, pasando por los intermedios.

| Plan | Idea | Ejemplos del vídeo |
|---|---|---|
| **Aggro** | Perseguir, golpear fuerte y matar. No piensa en agotar al rival; acepta que algunos golpes no se defiendan. | Raptors, T-Rex, Sinbad, Michelangelo |
| **Mid-range** | Agresión con calma: pega cuando tiene con qué, retrocede uno o dos turnos para recargar, se coloca bien. Si va por delante en vida, puede acabar ganando por agotamiento. | Achilles, Raphael, Tesla |
| **Value** | Sacar de tus cartas más de lo que el rival saca de las suyas: que gaste más, que descarte, que cada intercambio salga a tu favor. | Yennenga, Medusa, Blackbeard |
| **Fatiga** | Partida larga: pasar turnos, jugar todas las cartas y que el rival se quede sin mazo. Atacar también es una forma de pasar. | Elektra, Sun Wukong |

Ideas generales del vídeo:

- **El plan puede cambiar durante la partida.** Muchos héroes empiezan en un plan y acaban en otro: value que termina en fatiga, mid que termina en aggro.
- **El plan depende del rival.** Sun Wukong suele jugar a fatiga, pero contra Black Widow, que tiene 12 de vida, va aggro. Sherlock contra T-Rex también tiene que ir aggro.
- **También depende de quién empieza.** Mencionan un héroe que, si juega primero, tiene que ser más agresivo.
- **Hay excepciones a la línea.** Un héroe que no nombran con claridad es fatiga pura y a la vez muy ofensivo.
- **Robar cartas empuja hacia el aggro.** Un héroe que roba mucho presiona mejor. Para ellos, Feint es la carta ideal de tempo: obliga al rival a gastar una carta y tú no pierdes tamaño de mano.

## 2. Los cuatro estados de partida

Distintos de los planes: describen el momento de la partida, y cambian aunque el plan no cambie.

| Estado | Qué pasa |
|---|---|
| **Persecución** (*chase*) | Uno huye y el otro lo persigue. El que persigue maniobra con impulso y roba buscando defensas. |
| **Intercambio** (*brawl*) | Los dos se pegan. Aquí se decide quién es el agresor: el que roba más, el que hace descartar o el que obliga al otro a gastar impulsos. Es el momento de vigilar cuántas defensas quedan. |
| **Espera** (*stall*) | Manos llenas, cada uno en su esquina: maniobro y paso, sin prisa, porque voy por delante en el mazo. |
| **Escaramuza** (*skirmish*) | Se rompe la espera: alguien se queda sin turnos que pasar y entra con maniobra e impulso. |

Un héroe de fatiga a menudo tiene que meterse en el intercambio y ganarlo para ser él quien persigue. Por eso dicen que estados y planes no son lo mismo.

## 3. Dónde colocan a los héroes del bot

Solo los 41 héroes que juega el bot. "En vivo" indica si ya se ha jugado contra el bot en TTS (README, sección 2).

| Héroe | Plan según el vídeo | Momento | En vivo |
|---|---|---|---|
| Raptors | **Aggro**, pero dos turnos adelante y dos esperando, porque roban poco | 27:23 | sí |
| Michelangelo | **Aggro** puro, al nivel de T-Rex, sin plan de fatiga | 60:39 | no |
| Sinbad | **Aggro**: atacar casi todos los turnos; los Voyage le dan algo de value | 10:38 | sí |
| Loki | **Aggro**: roba mucho y pega fuerte; algo de value, más tempo que value | 70:19 | no |
| Chupacabra | **Mid** al principio, **aggro** al final, cuando empieza a usar su habilidad en el intercambio | 72:41 | no |
| Bigfoot | Se suele ver como **fatiga/value**; uno de ellos lo juega **aggro** y pasa a fatiga si no le salen cartas | 11:27, 68:40 | no |
| Achilles | **Aggro** de base que tira a **mid**, e incluso a value; la clave es cuándo dejar morir a Patroclus | 26:36 | sí |
| Raphael | **Mid-aggro**: agresivo todo el rato para ciclar las rojas, y remata con un golpe enorme | 59:51 | sí |
| Pandora | **Mid-value** que acaba en **mid-aggro**; tiene muy pocas defensas, tiene que pegar | 74:18 | no |
| Leonardo | **Mid** tirando a **value**: golpes enormes y te descoloca | 62:14 | no |
| Philippa | Se acerca **agresiva** pero gana por **value**, porque hace poco daño | 57:28 | no |
| Yennefer & Triss | **Value/control** (dos por uno constantes) que acaba **entre mid y aggro**; más value que Medusa | 59:03 | no |
| Little Red | **Mid-range con value**: no remata de golpe, va quitando vida punto a punto | 19:29 | no |
| Medusa | **Value**, con mitad aggro y mitad mid: hace descartar y por eso hay que ir a por ella | 08:13 | sí |
| Yennenga | **Value** puro: le duele descartar cualquier carta; combos de acciones extra | 22:38 | sí |
| Donatello | **Value**, con un plan de fatiga muy malo | 61:28 | no |
| Eredin | Empieza **value** y acaba en **control**; sin plan de fatiga | 56:42 | no |
| Blackbeard | **Value** puro que acaba en **value-fatiga** | 71:07 | no |
| Ciri | Muy versátil: empieza **mid-value** y acaba en **value-fatiga**; los mejores jugadores dicen que su plan de fatiga es muy bueno | 54:21 | no |
| Golden Bat | **Fatiga con value**, algo mid; contra algunos rivales hay que ir a matar rápido | 45:42 | no |
| Sun Wukong | **Fatiga/value**, pero aggro según el rival | 25:00 | sí |
| Elektra | **Fatiga** pura ("la reina de la fatiga"), aunque tiene un turno de combo | 32:49 | no |

**Dudosos** (el nombre no se entiende bien en los subtítulos):

- **Bullseye**: probablemente el "hyper-aggro" que tira a mid y necesita sus cartas de robo (33:36).
- **Daredevil**: probablemente la "máquina de fatiga" que aun así tiene que pegar (33:36).
- **Houdini**: no lo analizan (se lo saltan a los 40:50); solo lo citan entre los agresivos que les gustan (68:40).

**No aparecen** con claridad: Abe Sapien, Baba Yaga, Bloody Mary, Doctor Strange, George Washington, Hellboy, Dr. Jill Trent, John Henry, Liz Sherman, Luke Cage, Robin Hood, Rosie the Riveter, She-Hulk, Sherlock Holmes (solo como ejemplo de estados), Tomoe Gozen y Wyatt Earp.

## 4. Qué significa para el bot

- **La búsqueda no tiene la idea de "plan".** Decide con la función de evaluación, y el plan sale solo de sus pesos. Donde no basta se ha añadido a mano, héroe por héroe: Doctor Strange más agresivo (`adapter.HERO_EVAL`), y en la rama de trabajo actual el plan de Elektra (26/11) y el de Pandora (29/11).
- **Varias notas tuyas ya eran planes.** "Raptors: dos turnos adelante, dos atrás" es exactamente lo que dice el vídeo.
- **Una evaluación sola difícilmente juega bien los cuatro planes.** Un bot que valore mucho la amenaza inmediata jugará mejor el aggro que la fatiga. El banco de pruebas tiene que separar los resultados por plan del rival.

## 5. Banco de pruebas propuesto

Bot fijo con **Sinbad** (aggro) para medir siempre al mismo. Tú juegas cada rival **con su plan**, 5 partidas por rival, y la herramienta `decision_review.py` revisa las decisiones del bot.

| Plan del rival | Rival | Por qué |
|---|---|---|
| Aggro | Raptors | Aggro claro según el vídeo y probado en vivo |
| Mid-range | Achilles (o Raphael) | Ídem |
| Value | Yennenga (o Medusa) | Ídem |
| Fatiga | Sun Wukong | Ídem; ojo, contra según qué rivales va aggro |

Unas 20 partidas y unas 260 decisiones del bot: unos ±6 puntos de precisión en el porcentaje de errores del bot en general y unos ±12 por plan. Si un plan destaca, se juegan más partidas solo de ese.

La partida contra **Bigfoot** ya jugada sirve como referencia. Según el vídeo, Bigfoot puede jugarse aggro o fatiga, así que conviene apuntar cómo lo jugaste.
