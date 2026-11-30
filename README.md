# PBR Texture Atlas Generator — prototipo (MVP)

Aplicación de escritorio (Python + PySide6) que empaqueta varios materiales PBR en **un atlas por canal**
(Base Color, Normal, Roughness, Metallic) garantizando que **cada material ocupa exactamente las mismas
coordenadas y dimensiones en todos los atlas**.

## Instalación y ejecución en Windows

Requisitos: Python 3.10 – 3.13 (con "Add Python to PATH" marcado al instalarlo).

**Opción rápida:** doble clic en `run.bat` (crea `.venv`, instala dependencias y arranca la app).

**Manual** (PowerShell o CMD, dentro de esta carpeta):

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

También puedes pasar imágenes o carpetas como argumentos: `python main.py test_textures`.

### Pruebas automáticas

Doble clic en `run_tests.bat`, o:

```bat
pip install -r requirements-dev.txt
python -m pytest -v
```

(202 pruebas; las de interfaz usan Qt en modo `offscreen`, no abren ventanas.)

## Uso rápido

1. `File → Load sample test materials` (o arrastra la carpeta `test_textures` sobre la ventana).
2. Revisa el árbol **Materials**: cada material con sus 4 canales, miniaturas y tamaños.
3. **Canales personalizados:** pulsa **Channels…** (o `File → Manage channels…`) para añadir canales como
   Ambient Occlusion, Alpha/Opacity, Height, Emissive o Specular (hay presets) o definir los tuyos: nombre,
   sufijo de archivo, palabras clave de detección, valor por defecto y color del área sin usar. Al añadir un
   canal, las imágenes que estaban "Unassigned" y encajan con sus palabras clave se asignan solas. Cada canal
   nuevo obtiene su propio atlas con **exactamente el mismo layout** y pasa las mismas verificaciones.
   Para editar un canal (palabras clave, valor por defecto…) haz doble clic en él o usa *Edit selected…*; las
   imágenes ya asignadas se conservan y las que esperaban en "Unassigned" se re-detectan. Los canales base
   conservan nombre y sufijo, pero puedes cambiar sus palabras clave. Solo los personalizados se pueden eliminar
   (sus imágenes pasan a "Unassigned"). Cada canal con imágenes (o personalizado) tiene su pestaña en la vista
   previa desde el momento en que existe, marcada «not generated» hasta que pulsas *Generate atlases*.
4. **Grupos (materiales que deben quedar juntos):** selecciona dos o más materiales en el árbol (Ctrl/Mays+clic) y
   pulsa **Group selected…** (o `File → Group selected materials…`). Eliges nombre, dirección (horizontal = lado a
   lado, vertical = apilados), alineación (inicio / centro / final) y el orden de los miembros dentro del grupo.
   El grupo se empaqueta como **un único bloque rígido**, así que sus miembros quedan siempre contiguos aunque
   cambies el resto de materiales. Cada miembro conserva su padding + extrusión (hueco entre contenidos =
   `2 × (padding + extrusión)`). Un material solo pertenece a un grupo; renombrar un material conserva su grupo.
   Un bloque con piezas de tamaños muy distintos desperdicia espacio y puede exigir un atlas mayor: el informe
   indica el espacio sin usar dentro de cada bloque. **Edit group…** (o doble clic en la celda *Group* de un
   material, o clic derecho) permite cambiar nombre, dirección, alineación, orden y también añadir o quitar
   miembros (marcando/desmarcando; los materiales de otro grupo indican «now in …» y pasan a este al marcarlos).
   El grupo conserva su posición en la lista. **Ungroup** deshace el grupo. En la vista previa el bloque se
   dibuja con un contorno blanco discontinuo y el JSON exportado incluye los grupos.
5. Si algún archivo se asignó mal, corrígelo en la tabla **Imported images** (combos *Material* y *Channel*).
6. Elige ancho/alto del atlas (o *Auto*), padding, extrusión y heurística, y pulsa **Generate atlases**.
7. En la vista previa hay **una pestaña por cada canal** (base y personalizados), con «(not generated)» hasta que
   se genera su atlas y un aviso si ese canal no tiene ninguna imagen asignada. Cambia de pestaña de canal: el zoom y el desplazamiento se conservan, así que
   alternar entre canales permite ver a simple vista si algo se desplaza. Las casillas superponen las
   regiones de cada material y sus *slots* (zona con padding + extrusión). Rueda = zoom, arrastrar = mover.
8. El informe inferior muestra las 7 comprobaciones de verificación ejecutadas tras cada generación.
9. **Export PNG…** escribe `<nombre>_<Sufijo>.png` por cada canal (`_BaseColor`, `_Normal`, `_Roughness`,
   `_Metallic` y los personalizados, p. ej. `_AmbientOcclusion`) y `<nombre>.json` con las coordenadas y UVs de cada material.

Detección de canal por nombre (la palabra clave debe ser la última palabra significativa): `BaseColor/Base_Color/Albedo/
Diffuse/Color/BC`, `Normal/Nrm/NormalGL`, `Roughness/Rough`, `Metallic/Metalness/Metal`, y las palabras clave de
tus canales (p. ej. `AO`, `Ambient_Occlusion`, `Opacity`). Si dos canales comparten palabra, gana el más antiguo. Se ignoran `map`, `gl`,
`dx`, `2K`, `16bit`… al final del nombre (`Rock_Normal_GL_2K.png` → material `Rock_2K`, canal Normal).

## Crear el instalador / ejecutable para Windows

El ejecutable (`PBRAtlasGenerator.exe`) solo puede construirse **en Windows**. Todo está preparado para hacerlo con un comando:

1. Instala **Python 3.10–3.13** (con *Add Python to PATH*) y, para el instalador, **Inno Setup 6.3 o superior**
   (jrsoftware.org; opcional: sin él se genera igualmente la carpeta y el zip portable).
2. Doble clic en `build_windows.bat` (o `build_windows.bat --skip-tests` para ir más rápido). El script:
   ejecuta los tests → empaqueta con PyInstaller (`pbr_atlas.spec`) → **ejecuta el autodiagnóstico del programa ya
   empaquetado** (`PBRAtlasGenerator.exe --selftest`) y aborta si falla → crea el zip portable → compila el instalador.
3. Resultados en `dist\`:
   - `dist\PBRAtlasGenerator\PBRAtlasGenerator.exe` — la aplicación en una carpeta (no necesita Python).
   - `dist\PBRAtlasGenerator-<versión>-portable.zip` — esa carpeta comprimida, para usar sin instalar.
   - `dist\installer\PBRAtlasGenerator-Setup-<versión>.exe` — instalador.

**El instalador** instala por defecto *solo para tu usuario* (no pide administrador; en el diálogo puedes elegir
«para todos los usuarios»), crea el acceso del menú Inicio, un acceso de escritorio opcional y, si dejas marcada la
casilla, **asocia los archivos `.pbratlas`**: doble clic en un proyecto abre la aplicación con ese proyecto (internamente
ejecuta `PBRAtlasGenerator.exe "ruta\proyecto.pbratlas"`). Se desinstala desde *Aplicaciones* y deshace la asociación.
Una versión nueva se instala encima de la anterior (el `AppId` del `.iss` es fijo: no lo cambies). La versión sale de
`pbr_atlas/__init__.py` (`__version__`) y se propaga al ejecutable, al nombre del instalador y a *Help → About*.

Detalles útiles:
- La aplicación empaquetada **no tiene consola**: cualquier error inesperado se muestra en un diálogo con los detalles
  y se guarda en `%APPDATA%\PBRAtlasGenerator\error.log` (`Help → Open settings folder` abre esa carpeta). Si algo falla, ese
  archivo es lo que hay que enviar.
- `PBRAtlasGenerator.exe --selftest` comprueba una instalación en ~2 segundos (importar, empaquetar, verificar,
  exportar, guardar/abrir proyecto, ventana e hilos) sin tocar tus ajustes; escribe `selftest.log` y devuelve 0 si todo va bien.
- El ejecutable **no está firmado digitalmente**: Windows SmartScreen puede mostrar «Windows protegió su PC» la primera
  vez (*Más información → Ejecutar de todas formas*). Firmarlo requiere un certificado de firma de código de pago.
  No se usa UPX, para reducir los falsos positivos de antivirus.
- Tamaño: PySide6 pesa mucho. En la prueba en Linux la carpeta ocupa unos 240 MB y 146 MB comprimida; en Windows
  suele ser algo menor.
- Las preferencias (`settings.json`) y los proyectos no se tocan al reinstalar ni al desinstalar.

## Qué se guarda y dónde

- **Preferencias (automático):** al cerrar la app (y al cambiar canales o generar) se guardan los **canales**
  (personalizados y las palabras clave/colores editados de los base), los **ajustes del atlas** (tamaño, padding,
  extrusión, heurística), el **nombre de exportación** y el tamaño/posición de la ventana. Se cargan solos al abrir.
  Archivo: `%APPDATA%\PBRAtlasGenerator\settings.json` en Windows. Si el archivo está dañado se aparta como
  `settings.json.bad` y la app arranca con los valores por defecto (nunca se bloquea).
- **Proyectos (explícito, `File → Save project`, `Ctrl+S`):** archivo `.pbratlas` con las **imágenes** importadas, la
  **asignación de material y canal** de cada una (incluidas tus correcciones manuales), los **grupos**, los ajustes
  del atlas, el nombre de exportación y los canales personalizados que usa. No guarda píxeles, solo rutas: relativas
  al proyecto (así puedes mover juntos proyecto y texturas) con la ruta absoluta como respaldo.
  Menú `File`: *New project*, *Open project…* (`Ctrl+Shift+P`), *Save project* (`Ctrl+S`), *Save project as…*.
- Al abrir un proyecto se reemplazan los materiales actuales. Si faltan archivos o un grupo no se puede restaurar,
  se avisa y se carga el resto. Tus canales nunca se sobrescriben: los del proyecto solo se añaden si no existen.
- Los grupos viven en el proyecto y no en las preferencias porque dependen de qué materiales concretos hayas importado.
- **Aviso de cambios sin guardar:** al cerrar, empezar un proyecto nuevo u abrir otro, si hay cambios sin guardar
  (materiales importados, asignaciones, grupos, ajustes o nombre de exportación) aparece *Save / Discard / Cancel*
  con la casilla **«Don't remind me again»**. El título de la ventana muestra `*` mientras haya cambios. La casilla
  solo se recuerda si eliges Save o Discard (Cancel no la aplica) y con ella la app deja de preguntar y cierra sin
  guardar; se reactiva en cualquier momento con `File → Warn about unsaved changes`. No avisa si no hay nada que
  perder (por ejemplo, ventana vacía sin proyecto).
- **Proyectos recientes:** `File → Open recent` (hasta 10, el más reciente primero, se guardan entre sesiones). Los
  archivos que ya no existen aparecen desactivados («not found»); `Clear list` vacía la lista.
- **Abrir un proyecto desde fuera:** `python main.py proyecto.pbratlas` (o arrastrar el archivo sobre `run.bat`) abre
  el proyecto; el resto de argumentos se importan como imágenes o carpetas. Es lo que hará el doble clic cuando
  se asocie la extensión `.pbratlas` en el instalador de Windows.

## Cómo funciona el empaquetado

1. **Un material = un rectángulo.** El tamaño del material es el de su Base Color (o el mapa más grande si no
   hay Base Color). Si otro canal tiene distinta resolución se reescala a ese tamaño (con aviso), de modo que
   *todos los mapas de un material tienen siempre las mismas dimensiones*.
2. **Margen.** Cada material reserva un *slot* de `(w + 2m) × (h + 2m)` con `m = padding + extrusión`.
   Dentro del slot: padding (fondo) → extrusión (píxeles del borde replicados) → contenido original.
3. **MaxRects (sin rotación).** Se mantiene la lista de *rectángulos libres máximos*. Los slots se ordenan por
   lado mayor (desc.), área y nombre (resultado determinista, independiente del orden de importación). Cada
   slot va al hueco con mejor puntuación (Best Short Side Fit, Best Long Side Fit, Best Area Fit o
   Bottom-Left), en su esquina superior izquierda. Luego cada rectángulo libre que se solapa con el slot se
   divide en hasta 4 rectángulos máximos y se eliminan los contenidos en otros.
4. **Tamaño automático.** Se prueban tamaños potencia de 2 (hasta 8192) por área creciente; para cada uno se
   ensayan las 4 heurísticas y se queda la que ocupa menos. Con tamaño fijo, si no cabe se informa del error
   (nunca se escala ni se recorta en silencio).
5. **Un solo layout para todos los canales.** El empaquetado se hace **una vez**, solo con los tamaños. El
   resultado (`Layout`: nombre → `slot` y `rect`) es la única fuente de coordenadas; cada canal se renderiza
   con ese mismo layout. Si un material no tiene un canal, su región se rellena con un valor neutro
   (Normal plano, Roughness 1, Metallic 0, Base Color gris) para no descolocar los demás.
6. **Grupos.** Un grupo se convierte en un rectángulo compuesto (suma de los slots de sus miembros a lo largo de su
   dirección × el mayor a lo ancho) que MaxRects coloca como un elemento más; después se reparte entre los miembros
   según su alineación. La adyacencia es una propiedad del bloque, no del azar del empaquetado.
7. **Verificación independiente** (`core/verification.py`) tras cada generación: mismas dimensiones de todos
   los atlas, mismas dimensiones de región por mapa, sin solapes ni salidas del atlas, contenido idéntico píxel
   a píxel en cada canal, padding/extrusión exactos, nada escrito fuera de los slots y miembros de cada grupo contiguos y alineados.

## Pruebas (carpeta `tests/`)

| Requisito | Prueba |
|---|---|
| Mismas coordenadas en todos los canales | `test_each_material_occupies_the_same_coordinates_in_all_channels` (comparación + búsqueda independiente del mapa dentro del atlas) |
| Mismas dimensiones de región | `test_all_maps_have_the_same_region_dimensions` |
| Sin solapes | `test_no_material_overlaps_another` (geométrico y por propiedad de píxeles) |
| Padding/extrusión no alteran coordenadas | `test_padding_and_extrusion_do_not_alter_original_coordinates` (5 combinaciones) y `test_extrusion_changes_only_pixels_outside_the_content_regions` |
| Sin pérdida de información | `test_materials_lose_no_information` (contra los PNG originales leídos con PIL) y `test_export.py` (ida y vuelta PNG) |
| El verificador detecta errores | `test_verifier_detects_a_one_pixel_shift`, `test_verifier_detects_a_dimension_mismatch` |
| Empaquetador | `test_packer.py` (4 heurísticas × 5 semillas aleatorias, ajuste perfecto, determinismo…) |
| Grupos | `test_groups.py` (edición de grupos, adyacencia y alineación en todas las combinaciones, orden, estabilidad al añadir materiales, validaciones, detección de adyacencia rota, librería) y `test_gui_smoke.py` |
| Empaquetado | `test_packaging.py` (icono, versión del exe, `.spec`, `.iss` y asociación `.pbratlas`, script de compilación, registro de errores, autodiagnóstico) |
| Persistencia | `test_persistence.py` (preferencias, proyectos, archivos dañados o movidos, ficheros que faltan) y `test_gui_smoke.py` (sesiones consecutivas, guardar/abrir proyecto, aviso al cerrar en todos sus caminos, recientes, línea de comandos, pestañas) |
| Canales personalizados | `test_channels.py` (registro, detección), `test_library.py` (reasignación al añadir/quitar), `test_atlas_sync.py` (AO + Alpha con el mismo layout, relleno por defecto, exportación) |
| Interfaz real | `test_gui_smoke.py` (drop, combos, generación, vista previa, exportación, canal personalizado, **generar varias veces seguidas**) |

## Texturas de prueba

`test_textures/` contiene 4 materiales × 4 mapas con resoluciones distintas (256×256, 320×192, 128×224,
200×120) y patrones distintos (damero, rayas, anillos, puntos). Cada mapa lleva bordes de color/gris distintos
en cada lado y una etiqueta con material, canal y tamaño. Regenerar: `python generate_test_textures.py`.

## Estructura

```
main.py                      punto de entrada
pbr_atlas/core/              sin dependencias de Qt
  channels.py                Channel, ChannelRegistry (canales base + personalizados), detección por nombre
  imageio.py / material.py   carga RGBA y Material (tamaño único por material)
  library.py                 importación, asignación manual, conflictos
  packer.py                  MaxRects (Rect, heurísticas, pack_rects)
  atlas.py                   plan_layout() + render_channel()/render_atlases()
  verification.py            comprobaciones de sincronización
  export.py                  PNG + JSON
  persistence.py             preferencias (%APPDATA%) y archivos de proyecto .pbratlas
pbr_atlas/crashlog.py        registro de errores inesperados (error.log) · selftest.py: autodiagnóstico
pbr_atlas/assets/            icono (icon.png / icon.ico; se regenera con generate_icon.py)
pbr_atlas.spec, packaging/   receta de PyInstaller y generador de la versión del .exe
installer/                   script de Inno Setup (instalador y asociación .pbratlas)
build_windows.bat            construye todo (tests → exe → autodiagnóstico → zip → instalador)
  testdata.py                generador de texturas sintéticas
pbr_atlas/ui/                PySide6: ventana, panel de librería, diálogos de canales y de grupos, ajustes, vista previa, worker en hilo
tests/                       pytest
```

## Límites conocidos del prototipo

- Todo se procesa a 8 bits por canal (un PNG de 16 bits se reduce a 8 con aviso). Cada atlas RGBA de 8192² ocupa
  256 MB en memoria; hay 4 a la vez.
- Sin rotación de rectángulos (rotar rompería los mapas normales); un solo atlas (sin multipágina).
- El padding rellena con el color de fondo; la extrusión replica el píxel del borde.
- La interfaz está en inglés; el código y los comentarios también.
