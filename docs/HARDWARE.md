# Hardware del equipo de cabina

Subfase 0.5 del plan. **Esto no es una compra:** es fijar los requisitos, comparar tres caminos y dejar una
elección escrita con su motivo y su costo. La compra ocurre al final de la fase 2, cuando el detector ya se
haya medido contra la línea base.

Investigado el 3 de diciembre de 2026. Cada afirmación trae su fuente, y lo que no se pudo verificar está
marcado como tal: en la comparación de hardware casi todo lo que se encuentra en línea es material de
mercadeo de un vendedor.

---

## 1. El hallazgo que cierra una puerta antes de empezar

La idea obvia y barata —comprar una tableta Android robusta cualquiera y conectarle una cámara IR por
USB— **no sirve**, y conviene saberlo antes de comparar precios.

Android soporta cámaras USB (UVC), pero por un camino que la documentación de AOSP describe para
*"lightweight use cases such as video chatting and photo kiosks"* y dice explícitamente que **no** está
diseñado para *"performance-intensive, complex tasks involving high-resolution and high-speed streaming"*.
La configuración de ejemplo de esa misma página topa 1280×720 a **15 fps**. Y no es algo que podamos
agregarle a un equipo ajeno: requiere que el fabricante haya compilado el kernel con
`CONFIG_USB_VIDEO_CLASS`, declarado `android.hardware.usb.host`, incluido el servicio
`android.hardware.camera.provider-V1-external-service` con su `external_camera_config.xml` y ajustado
SEPolicy ([AOSP, external USB cameras](https://source.android.com/docs/core/camera/external-usb-cameras)).
La bandera `android.hardware.camera.external` dice que el equipo *"can support"* una cámara externa: es
opcional para el fabricante ([PackageManager](https://developer.android.com/reference/android/content/pm/PackageManager#FEATURE_CAMERA_EXTERNAL)).

**Consecuencia:** la cámara tiene que ir en el bus MIPI CSI del propio equipo. O sea que el equipo se
**especifica con la cámara**, no se le agrega después. Eso elimina de entrada la familia "tableta robusta +
cámara USB" y mueve la decisión a equipos que se arman o se encargan con la cámara dentro.

---

## 2. Requisitos, con número y con motivo

Lo que el plan pedía fijar antes de comparar modelos. Un requisito sin número no filtra nada.

| Requisito | Umbral | Por qué ese número |
|---|---|---|
| **Apertura del equipo** | Tiene que dejar instalar nuestra app con servicio en primer plano, `WakeLock` y exclusión de optimización de batería | Sin esto no hay producto, solo un equipo ajeno. Es el requisito que descarta a casi todos los DMS comerciales |
| **Cuadros por segundo** | ≥ 30 fps a la resolución de landmarks; 60 fps deseable | Un parpadeo dura 100 a 400 ms. A 15 fps, un parpadeo de 150 ms son dos cuadros: la **velocidad de apertura** no se puede medir, y esa es media métrica del ADR 009 |
| **Sensor** | Monocromo, **obturador global**, sensible en NIR, sin filtro de corte IR | El obturador rodante deforma el párpado en movimiento y la cabeza en una cabina que vibra. Monocromo porque el color no aporta y cuesta luz |
| **Resolución** | Que el ojo ocupe ≥ 60 px de ancho a la distancia real de cabina (0,7 a 0,9 m) | Es el número que hay que **medir en banco**, no asumir. Con 1600 px de ancho y un lente de ~60° la cara cae en ~400 px y el ojo en 60 a 70, pero depende del lente |
| **Longitud de onda** | **850 nm y 940 nm**, las dos. Ver §5 | La decisión no es una u otra: Guardian, de Seeing Machines, usa LEDs centrados en las dos |
| **Iluminador IR** | Alcance y ángulo para 0,7 a 0,9 m, con validación de seguridad fotobiológica (IEC 62471) | Es un LED apuntado a los ojos de una persona diez horas al día. A 940 nm hace falta más potencia, y más potencia sube el requisito de seguridad |
| **SoC** | Con NPU **y con un camino de inferencia soportado** por el runtime que elegimos | Esto es lo que decide la comparación. Ver §3 |
| **Alimentación** | 9 a 36 V, protección de polaridad invertida y de *load dump*, apagado seguro y arranque automático | 12 V en liviano y 24 V en camión. El *load dump* de un alternador es un pico real, no un caso de laboratorio |
| **Térmica** | Rango de operación de −10 a 70 °C como mínimo, medido con throttling | Una cabina al sol en Colombia no es el rango del catálogo. El throttling térmico es un modo de falla del ADR 002, con métrica propia |
| **Montaje** | Posición y ángulo con vista despejada de la cara sin crear punto ciego | El manual de instalación es parte del producto: un equipo bien instalado y uno torcido dan métricas distintas |

---

## 3. El requisito que manda sobre los demás: el runtime de inferencia

El ADR 002 fijó LiteRT con delegado de GPU y la NPU del SoC. Al verificarlo en la documentación oficial
apareció el criterio que ordena toda la comparación.

La página de NPU de LiteRT lista los proveedores con camino soportado a través de la API `CompiledModel`:
**Qualcomm AI Engine Direct**, MediaTek NeuroPilot, Google Tensor (marcado *Beta*), Intel OpenVino y
Samsung Exynos AI LiteCore. Dice también que *"NPU only supports arm64-v8a"* y que *"API level 31+ is
required for NPU support"*, y entrega los módulos de runtime de Qualcomm por versión de arquitectura
Hexagon: `qualcomm_runtime_v65` hasta `v81`
([LiteRT NPU](https://developers.google.com/edge/litert/next/npu)).

**Rockchip no aparece en esa lista.** En un RK3588 la NPU se usa con RKNN, la cadena propia de Rockchip, que
es otra cadena de herramientas, otra conversión de modelo y otro formato que mantener; o se renuncia a la
NPU y se corre sobre la GPU Mali con el delegado de GPU, que sí está documentado y soportado
([LiteRT GPU](https://developers.google.com/edge/litert/android/gpu)).

Dos correcciones a lo que teníamos escrito, verificadas en la fuente:

- NNAPI: la guía de migración del NDK dice que *"was introduced in Android 8.1 ... and deprecated in
  Android 15"*, y **no da fecha de remoción**
  ([migration guide](https://developer.android.com/ndk/guides/neuralnetworks/migration-guide)). El "se
  empieza a remover en 2027" de `ARQUITECTURA.md` §1.3 viene de fuentes secundarias y no de Google. La
  decisión de no construir sobre NNAPI no cambia; la fecha sí hay que dejar de citarla.
- El delegado clásico de GPU **no** está marcado como deprecado en su página; sigue documentado con la API
  de `Interpreter`. Lo que Google recomienda ahí es usar LiteRT a través de Google Play services.

### La condición del ADR 017, verificada el 3 de diciembre de 2026

El ADR 017 quedó condicionado a que la versión de arquitectura Hexagon del QCS6490 estuviera entre las que
publica LiteRT (`v65` a `v81`). Resultado: **está, es v68.** Con dos advertencias sobre de dónde sale el dato.

| Fuente | Qué dice | Qué tan primaria es |
|---|---|---|
| `quic/ai-hub-models` (GitHub de Qualcomm Innovation Center) | Lista **QCS 6490** entre los *"IoT Platforms"* soportados por AI Hub, y lista *"LiteRT (TensorFlow Lite) — Android, Linux"* entre los runtimes soportados | **De Qualcomm.** Confirma que el camino QCS6490 + LiteRT existe en su propia documentación |
| `pytorch/executorch`, `backends/qualcomm/serialization/qc_schema.py` | `QcomChipset.QCM6490: SocInfo(QcomChipset.QCM6490, HtpInfo(HtpArch.V68, 2))` — y `QCM6490 = 93  # v68` | **Secundaria**, pero es el mapeo que usa una cadena de herramientas real contra el backend QNN, no una nota de prensa |

Las dos advertencias: el valor `v68` sale de un proyecto de terceros, no de una tabla de Qualcomm; y
`docs.qualcomm.com` y el portal de AI Hub **se renderizan por JavaScript**, así que la tabla oficial de
`dsp_arch` por SoC no se puede leer con las herramientas de esta sesión. Queda como confirmación pendiente
—con el ODM, por escrito, en la cotización— pero ya no es un bloqueo: `v68` está en la lista, el ODM lo
confirma o lo desmiente en una línea, y hay dos fuentes independientes apuntando al mismo número.

Dato adicional del mismo archivo, útil para la fase 2: el QCM6490 trae **2 MB de VTCM**, que es la memoria
rápida del acelerador. Es el número que limita el tamaño de modelo que corre sin partirse, y hay que tenerlo
a la vista al diseñar las tres etapas, no después.

---

## 4. Los tres caminos

### A. SBC con SoC Qualcomm y Android, más cámara MIPI

Candidato concreto: **RUBIK Pi 3** (Thundercomm), QCS6490, NPU de 12 TOPS declarados, con Android 13 entre
los sistemas soportados. Anunciada en 179 USD
([Hackster](https://www.hackster.io/news/thundercomm-s-rubik-pi-3-edge-ai-board-developed-with-qualcomm-goes-on-sale-for-179-529c9a8384c2));
hoy las listas no coinciden: 227,84 USD en [Arrow](https://www.arrow.com/en/products/rubikpi-03-u8a-3690000/thundercomm.html)
y marcada sin existencias, 329 EUR en Amazon.de, y la [página del fabricante](https://www.thundercomm.com/product/rubik-pi/)
muestra un rango. La alternativa de la misma familia es el **Qualcomm RB3 Gen 2 Core Kit** (también
QCS6490), 399 USD en Arrow y 499 USD en otro distribuidor; el *Vision Kit* 699 USD.

| A favor | En contra |
|---|---|
| Es la única familia cuyo camino de NPU está en la documentación de LiteRT. El runtime es lo único que no se puede cambiar después sin repetir la fase 2 | Es un kit de desarrollo: sin caja, sin entrada de 9 a 36 V, sin diseño térmico y sin montaje |
| Android 13, arm64, API ≥ 31: cumple los requisitos que la página de NPU exige | Disponibilidad irregular y precios de reventa inflados |
| Sirve de banco de pruebas desde la fase 1 sin comprometer la compra | ~~Hay que verificar que la versión de HTP del QCS6490 esté en la lista `v65`–`v81`~~ Verificado: es `v68` (§3) |

### B. SOM o placa RK3588 industrial de un ODM, con la cámara integrada

Varios ODM ofrecen placas RK3588 con 2× MIPI-CSI de 4 carriles, Android 12 a 15, entrada de 12 V estándar
con 9 a 36 V de rango amplio y, "a pedido", entrada de 24 V con protección de *load dump* de 60 V; las
variantes industriales usan el RK3588J, especificado de −40 a 85 °C. El único precio publicado es de un kit
de desarrollo, 159 a 389 USD
([androidboard.tech](https://www.androidboard.tech/Product-Center/1921.html)).

**Advertencia sobre esta fuente:** todo lo anterior sale de páginas de producto de un mismo vendedor, con
listados casi duplicados por país, y no se pudo confirmar en una segunda fuente independiente. No mencionan
homologación vehicular (E-mark, ISO 16750). Son datos para pedir una cotización, no para decidir.

| A favor | En contra |
|---|---|
| Es lo más cercano a un producto de cabina: voltaje amplio, rango industrial y un ODM que puede integrar cámara, caja y montaje | **La NPU queda fuera de LiteRT.** O se adopta RKNN —otra cadena de herramientas y otra conversión— o se corre en la GPU Mali y se pierde el acelerador |
| 6 TOPS alcanzan de sobra para tres etapas de modelos pequeños | Las especificaciones vienen de un solo vendedor y hay que verificarlas con cotización y muestra |

### C. Equipo DMS comercial, solo si deja instalar software propio

No se encontró documentación pública de Streamax, Howen, Jimi, Cipia ni de ningún otro fabricante que
diga si sus equipos permiten instalar una aplicación propia. **Eso es el resultado, no una búsqueda
incompleta:** la apertura del equipo no se publica, así que no se puede evaluar desde afuera y tiene que ser
una pregunta explícita en la solicitud de cotización. Y aun si la respuesta fuera sí, el equipo comercial
entrega el veredicto y no la señal cruda, que es justo lo que el ADR 009 decidió no entregar a un tercero.

Lo que sí aporta esta familia es una **referencia de calidad** (ADR 008). El documento público de
compatibilidad de gafas de Seeing Machines ya nos sirvió para fijar un criterio de aceptación medible (§5).

---

## 5. Longitud de onda: la respuesta es las dos, y hay una prueba que la decide

El plan planteaba 940 nm contra 850 nm como una disyuntiva. La evidencia dice que el sistema de referencia
del sector usa **ambas**: *"Guardian by Seeing Machines operates using near-infrared LEDs, centred on
wavelengths at 850nm and 940nm"*
([Eyewear Guidance, 26-10-2022, §4](https://tcp.seeingmachines.com/wp-content/uploads/Eyewear-Guidance-Document_26102022.pdf)).

El compromiso real, con las dos mitades:

- **A favor de 940 nm:** la luz solar lleva mucha menos energía a 940 nm que a 850 nm, lo que elimina en
  buena parte el problema de que el sol ciegue la imagen, y el brillo rojo visible es menor
  ([Embedded](https://www.embedded.com/breaking-down-misconceptions-about-driver-monitoring-systems/)).
- **A favor de 850 nm:** la eficiencia cuántica del sensor de silicio es bastante más alta. Cifras de
  vendedor, sin verificar: ~18% a 850 nm contra ~7% cerca de 950 nm, y una responsividad a 940 nm de
  alrededor de la mitad de la de 850 nm ([tech-led](https://tech-led.com/850nm-vs-940nm-infrared-leds-night-vision-covert-illumination-comparison/)).
  Menos eficiencia significa LEDs más potentes, y eso sube el requisito de seguridad fotobiológica
  (IEC 62471).

### El criterio de aceptación de gafas, que podemos adoptar tal cual

Del mismo documento, §1.2 y §1.4: Guardian funciona mejor con lentes de **transmisión IR mayor al 50%**, y
el objetivo de la prueba de campo es *"a transmittance of greater than 50% and reflectance of less than
20%"* a 940 nm, medible con instrumentos de mano de transmitancia y reflectancia IR (lista marcas y modelos
de ejemplo, sin respaldarlos). Además: las gafas polarizadas **no** afectan al sistema; lo que falla son los
lentes que reflejan o bloquean IR, y su lista de gafas no recomendadas está llena de **gafas de seguridad
industrial** con lente humo y tratamiento antiempañante — justo la población de una flota. Las reflexiones
especulares aparecen o no según la pose de la cabeza, que es otra razón para medir con la cabeza en
movimiento y no con una foto.

**Esto habilita una prueba barata que se puede hacer antes de comprar nada:** medir con un instrumento de
mano la transmitancia y la reflectancia a 940 nm de las gafas que **realmente usan** los conductores de la
flota que consigamos (subfase 0.6). Si una fracción grande no pasa el 50%, el iluminador de 850 nm deja de
ser opcional.

Una nota al margen que confirma el ADR 013: el mismo documento define microsueño por una combinación de
indicadores —cierre incontrolado, giro de ojos, cabeceo con pérdida de tono muscular—. O sea que el
sistema de referencia también lo trata como una **inferencia** a partir de varias observaciones, no como
algo que una cámara observe directamente.

---

## 6. Decisión

**El equipo es de la familia A: SoC Qualcomm con Android, cámara monocroma de obturador global en MIPI CSI
e iluminador doble de 850 y 940 nm.**

El motivo es uno y es el del §3: **el runtime de inferencia es lo único de esta lista que no se puede
cambiar después sin repetir la fase 2.** Una caja, una fuente de 24 V o un lente se cambian; la cadena de
conversión de modelos y el acelerador se meten en todo el trabajo de las fases 2 y 3. Qualcomm es la única
familia de las tres cuyo camino de NPU está en la documentación de LiteRT, que es el runtime que ya
elegimos. Rockchip obligaría a adoptar RKNN —una segunda cadena de herramientas y un segundo formato— o a
renunciar a la NPU, y ninguna de las dos se paga con el ahorro de la placa.

En concreto, en dos tiempos:

1. **Banco de pruebas, desde la fase 1:** RUBIK Pi 3 con Android 13, un módulo OV2311 monocromo de
   obturador global (1600×1300 a 60 fps, MIPI de 2 carriles, sin filtro IR) e iluminadores de 850 y 940 nm
   conmutables. Esto corre el detector y las pruebas de gafas sin comprometer la compra.
2. **Equipo de producción, al final de la fase 2:** cotizar a ODM una unidad de cabina con SoC QCS6490 o
   equivalente, entrada de 9 a 36 V con protección de *load dump*, rango térmico medido y la cámara IR
   integrada. **En la misma solicitud se cotiza en paralelo una unidad RK3588J**, para tener el precio de la
   alternativa; si la diferencia por equipo fuera grande, la decisión se revisa con el costo de RKNN sobre
   la mesa y no de memoria.

Lo que esta decisión **no** resuelve y queda como condición: hay que confirmar que la versión de
arquitectura Hexagon del QCS6490 esté entre las que publica la página de NPU (`v65` a `v81`), y conseguir
una unidad de cabina de verdad y no un kit de desarrollo. Si lo primero falla, la decisión se cae y hay que
volver a esta tabla.

---

## 7. Costo por equipo

Las dos columnas son cosas distintas y conviene no confundirlas: un banco de pruebas se compra una vez.

| Partida | Banco (1 unidad) | Producción, estimado |
|---|---|---|
| Placa o SOM | 180 a 330 USD (lista 179; reventa hasta 329 EUR) | 120 a 200 USD, por cotizar |
| Cámara monocroma de obturador global | 99 a 136 USD (Leopard Imaging 99; Arducam 115,76 y 136,24; Kubii 118,45 EUR) | 40 a 100 USD a volumen, por cotizar |
| Iluminador IR doble, lente y filtro | 30 a 60 USD | 15 a 30 USD |
| Caja, fuente de 9–36 V, cableado y montaje | 60 a 120 USD armado a mano | 40 a 80 USD |
| **Total por equipo** | **370 a 650 USD** | **215 a 410 USD, sin verificar** |

Sobre el total de producción hay que sumar, para Colombia, el 19% de IVA y el arancel que aplique a la
importación, más el flete. La cifra de producción es una **banda derivada de precios de desarrollo**, no una
cotización: nadie cotizó nada todavía, y por eso la compra está al final de la fase 2 y no ahora.

---

## 8. Lo que falta verificar, en orden de lo que más bloquea

El punto que encabezaba esta lista —la versión de Hexagon del QCS6490— salió de ella el 3 de diciembre de
2026: es `v68` y está en la lista de LiteRT (§3). Queda sólo como confirmación por escrito del ODM.

1. **Disponibilidad real** de una RUBIK Pi 3 o de un RB3 Gen 2, que hoy aparece sin existencias en el
   distribuidor que publica precio.
2. **Respuesta del OV2311 a 940 nm** en su hoja de datos: las páginas de los módulos dicen "sin filtro IR" y
   "alta eficiencia cuántica en NIR", pero ninguna publica la curva.
3. **Apertura de los equipos DMS comerciales**, como pregunta escrita en la solicitud de cotización, junto
   con el precio por equipo y si entregan la señal cruda.
4. **Prueba de gafas de la flota real** con un instrumento de mano, contra el criterio de >50% de
   transmitancia y <20% de reflectancia a 940 nm.
5. **Homologación vehicular** (E-mark, ISO 16750) de lo que cotice el ODM, y qué exige la normativa
   colombiana para un equipo instalado en cabina.
6. **`dsp_arch` del QCS6490 en una tabla de Qualcomm**, cuando haya un navegador a mano o acceso al SDK de
   AI Engine Direct. Es cerrar con fuente primaria algo que hoy está confirmado por dos fuentes
   independientes.

---

## Fuentes

- [AOSP — External USB cameras](https://source.android.com/docs/core/camera/external-usb-cameras)
- [Android — `PackageManager.FEATURE_CAMERA_EXTERNAL`](https://developer.android.com/reference/android/content/pm/PackageManager#FEATURE_CAMERA_EXTERNAL)
- [Android NDK — NNAPI migration guide](https://developer.android.com/ndk/guides/neuralnetworks/migration-guide)
- [LiteRT — NPU](https://developers.google.com/edge/litert/next/npu) y [GPU](https://developers.google.com/edge/litert/android/gpu)
- [Seeing Machines — Eyewear Guidance Document, 26-10-2022](https://tcp.seeingmachines.com/wp-content/uploads/Eyewear-Guidance-Document_26102022.pdf)
- [Embedded — Breaking down misconceptions about driver monitoring systems](https://www.embedded.com/breaking-down-misconceptions-about-driver-monitoring-systems/)
- [tech-led — 850nm vs 940nm infrared LEDs](https://tech-led.com/850nm-vs-940nm-infrared-leds-night-vision-covert-illumination-comparison/) (cifras de vendedor, sin verificar)
- [Hackster — RUBIK Pi 3 a 179 USD](https://www.hackster.io/news/thundercomm-s-rubik-pi-3-edge-ai-board-developed-with-qualcomm-goes-on-sale-for-179-529c9a8384c2) ·
  [Thundercomm RUBIK Pi 3](https://www.thundercomm.com/product/rubik-pi/) ·
  [Arrow RUBIKPI-03](https://www.arrow.com/en/products/rubikpi-03-u8a-3690000/thundercomm.html) ·
  [Thundercomm RB3 Gen 2](https://www.thundercomm.com/product/qualcomm-rb3-gen-2/) ·
  [Arrow RB3G2 Core Kit](https://www.arrow.com/en/products/rb3g2-core-kit/thundercomm)
- [Leopard Imaging — módulos OV2311](https://leopardimaging.com/product-tag/ov2311/) ·
  [Arducam OV2311 NoIR para Raspberry Pi](https://www.arducam.com/arducam-ov2311-mipi-2mp-global-shutter-camera-module-for-raspberry-pi-noir.html) ·
  [Arducam OV2311 para Jetson](https://www.robotshop.com/products/arducam-2mp-ov2311-global-shutter-m12-noir-mono-camera-module-jetson-nano)
- [Qualcomm AI Hub Models — chipsets y runtimes soportados](https://github.com/quic/ai-hub-models/blob/main/README.md) (repositorio de Qualcomm Innovation Center)
- [ExecuTorch — `qc_schema.py`, mapeo de SoC a arquitectura HTP](https://github.com/pytorch/executorch/blob/main/backends/qualcomm/serialization/qc_schema.py) (de terceros)
- [androidboard.tech — SOM RK3588 industrial](https://www.androidboard.tech/Product-Center/1921.html) (vendedor único, sin verificar) ·
  [Geniatech — QCS6490 vs RK3588](https://www.geniatech.com/qcs6490-vs-rk3588/) (vendedor)
