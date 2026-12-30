#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auditoria.py — LB GAS 23 · Auditoría estricta del repositorio publicado

POR QUE EXISTE ESTE ARCHIVO
---------------------------
El 20 de octubre de 2026 se descubrió que la corrección del error 15 llevaba
semanas ausente del `index.html` publicado. Estaba documentada en el registro
de errores y borrada del código: una entrega completa la había regresado a un
estado anterior y nadie lo verificó. El sitio mostraba 266 competidores donde
hay 38.

Ningún error de este proyecto se ha detectado solo. Todos los encontró alguien
mirando. Este script es ese alguien, todas las semanas.

QUE AUDITA, Y POR QUE ASI
-------------------------
El bloque más importante es el CENTINELA DE REGRESIONES: una lista de marcas
de código que DEBEN existir y de patrones que NO deben existir, cada una atada
al número de error que la originó. Si una corrección se pierde otra vez, la
auditoría lo dice el lunes siguiente y no en una captura de pantalla de un
cliente.

SEVERIDADES
-----------
  CRITICO  rompe el producto o publica un dato falso. Sale con código 1.
  ALERTA   hay que revisarlo esta semana.
  AVISO    contexto que conviene saber.

Uso:
    python3 auditoria.py [ruta_del_repo]        # por omisión, el directorio actual
    python3 auditoria.py --markdown             # salida para pegar en un reporte
"""
import csv
import collections
import datetime
import io
import json
import os
import re
import subprocess
import sys

HOY = datetime.date.today()
SERIE_ARRANCA = "2026-08-19"      # regla 1.2: irrecuperable
BITACORA_ARRANCA = "2026-10-01"

CRITICO, ALERTA, AVISO, BIEN = "CRITICO", "ALERTA", "AVISO", "BIEN"

# ─────────────────────────────────────────────────────────────────────
#  CENTINELA DE REGRESIONES
#
#  Cada entrada ata una corrección del registro de errores a una marca
#  verificable en el código. Si la marca desaparece, la corrección se
#  perdió. Esto es lo que no existía cuando el error 15 volvió.
# ─────────────────────────────────────────────────────────────────────
DEBE_EXISTIR = [
    # (archivo, marca, error, qué protege)
    ("index.html", "function unicas(", 18,
     "colapsar registros a una fila por estación"),
    # Error 25 (23 de noviembre de 2026). Las dos funciones que agrupaban por
    # el NOMBRE del municipio. El bloque FUNCIONAL mide la propiedad sobre lo
    # que el navegador pintó; estas marcas solo cubren el caso de que ese
    # bloque no corra, que es la lección del error 20: una comprobación que no
    # se ejecuta reporta igual que una que pasa.
    ("index.html", "var geoDim =", 25,
     "la comparativa agrupa por (estado, municipio), no por el nombre"),
    ("index.html", "vecesNombre", 25,
     "la etiqueta de la comparativa lleva el estado cuando el nombre se repite"),
    ("index.html", "x.etq = (veces[x.m] > 1", 25,
     "el chip de plaza desambigua los municipios homónimos"),
    ("index.html", "if (dim.key === \"estacion\" && !hayGeo) {", 25,
     "la rama que recorta ya no afirma que la fuente no trae ubicación"),
    ("index.html", "var PISO_COMPARA =", 25,
     "el piso declarado de los extremos de la comparativa (P4)"),
    ("index.html", "var est = unicas(rows)", 18,
     "render() separa registros de estaciones"),
    ("index.html", "unicas(rows).filter", 18,
     "la rejilla espacial se indexa con estaciones únicas"),
    ("index.html", "function acumularGrupo(", 17,
     "el panel de operador cuenta permisos distintos, no registros"),
    ("index.html", "sitiosN", 17,
     "conteo de estaciones distintas por grupo operador"),
    ("index.html", "function permitKey(", 4,
     "normalización de los dos formatos de permiso"),
    ("index.html", "function esc(", 0,
     "escapado de HTML contra XSS"),
    ("index.html", "paresValidos", 15,
     "la dinámica descarta pares de cortes no consecutivos"),
    ("index.html", "diasEntreCortes", 15,
     "criterio de días consecutivos"),
    ("index.html", "Content-Security-Policy", 0,
     "política de seguridad de contenido"),
    ("index.html", "avisoModal", 0,
     "aviso de privacidad LFPDPPP"),
    ("index.html", ".consent[hidden]", 0,
     "la regla que permite ocultar el banner de consentimiento"),
    ("index.html", "function topeEstrategia(", 0,
     "tope del pacto SENER"),
    ("index.html", "precio >= t.valor", 0,
     "el precio EXACTAMENTE en el tope no cumple (pacto dice 'menor a')"),
    ("index.html", "function bandaTamano(", 0,
     "índice de tamaño del DENUE"),
    ("index.html", "porCoord", 23,
     "las estaciones que comparten coordenada exacta se agrupan en un marcador: "
     "sin esto la de abajo queda inalcanzable a cualquier zoom"),
    ("index.html", "d.hermanos", 22,
     "no atribuye un nombre del DENUE compartido por dos estaciones vecinas"),
    ("index.html", "pintarMapaInterno(unicas(rows))", 21,
     "el mapa colapsa a una fila por estación: sin esto dibuja un marcador "
     "por registro y apila hasta siete en la misma coordenada"),
    ("index.html", "var rows = unicas(filas || [])", 24,
     "renderRail colapsa adentro: el repintado por resize le pasaba scoped() y "
     "el riel decía 96,466 estaciones con los percentiles sobre renglones"),
    ("index.html", "var base = unicas(periodRows())", 24,
     "candidatasDe y computeMercado colapsan adentro: los selectores listaban "
     "la misma estación una vez por corte y el umbral m.n >= 2 lo pasaban 476 "
     "municipios de una sola estación"),
    # Error 26 (24 de noviembre de 2026). tableRows tiene dos llamadores y solo
    # uno pasaba el conjunto colapsado: la exportacion entregaba 96,877
    # renglones donde la tabla declaraba 13,854.
    ("index.html", "unicas(rows || []).filter(function (r) {", 26,
     "tableRows colapsa adentro: la exportacion coincide con la tabla"),
    ("index.html", "var hayBusqueda =", 26,
     "el conteo del Explorador declara su denominador con el buscador activo"),
    ("index.html", "estaciones que pasan el filtro", 26,
     "el rotulo del denominador de P6"),
    # Error 27 (30 de noviembre de 2026). universoLocal reconstruia su universo
    # con periodRows() crudo en la rama de alcance degradado: factor 7.00 sobre
    # 1,198 estaciones sin 2 vecinos en el radio, y 727 municipios de menos de 8
    # estaciones burlaban el umbral de muestra de bandaLocal.
    ("index.html", "mercadoBase = base;", 27,
     "computeMercado publica el conjunto colapsado: una sola definicion del "
     "padron del periodo vigente"),
    ("index.html", "var crudo = mercadoBase.length", 27,
     "universoLocal clasifica sobre estaciones unicas, no sobre registros"),
    # Error 28 (30 de noviembre de 2026). enc[0] sobre periodRows() es la primera
    # fila del archivo, y fallback.csv viene en orden ascendente de fecha: con
    # "Todos los periodos" devolvia el corte MAS VIEJO. 748 estaciones (5.4%)
    # publican un Regular distinto entre el primero y el ultimo corte.
    ("index.html", "var enc = unicas(periodRows().filter(function (r) { return r.permiso === p; }));", 28,
     "filaVec toma la fila vigente, no la mas vieja de la ventana"),
    ("index.html", "var enc = unicas(state.rows.filter(", 28,
     "filaSim toma la fila vigente: el boton Precio actual del simulador"),
    ("index.html", "var enc = unicas(periodRows().filter(function (r) { return permitKey(r.permiso) === k; }));", 28,
     "filaPorPermiso toma la fila vigente: Mis estaciones y el briefing"),
    # Error 29 (7 de diciembre de 2026). La llave de bandaCache era
    # etiqueta|producto|n y en alcance "radio" la etiqueta es la misma cadena
    # para todo el pais: 321 estaciones compartian "5 km a la redonda|regular|8"
    # y recibian los percentiles del vecindario de otra. 22 de 60 insignias
    # sondeadas en el navegador no eran las suyas.
    ("index.html", "function llaveUniverso(", 29,
     "la llave de bandaCache identifica el universo, no lo describe"),
    ("index.html", "llaveUniverso(r, uni.ref)", 29,
     "bandaLocal usa la llave que identifica el universo"),
    # Error 30 (7 de diciembre de 2026). Los dos selectores geograficos:
    # (a) identificaban el municipio por su NOMBRE —"Juarez" entregaba las 232
    # estaciones de cuatro entidades— y (b) contaban REGISTROS en sus
    # etiquetas: "Sin ubicacion (147)" para 21 estaciones, factor 7.00.
    ("index.html", "function fijarSelectMunicipio(", 30,
     "el valor del selector de municipio es (estado)\u00BB(municipio)"),
    ("index.html", "var k = (r.estado || \"?\") + \"\\u00BB\" + r.municipio;", 30,
     "la lista de municipios se agrupa por (estado, municipio)"),
    ("index.html", "Object.keys(sinMuniSet).length", 30,
     "el selector de municipio cuenta estaciones, no registros"),
    ("index.html", "Object.keys(sinUbicSet).length", 30,
     "el selector de estado cuenta estaciones, no registros"),
    ("xml_a_csv.py", "_conservar_sin_borrar", 13,
     "el histórico y la bitácora nunca se recortan"),
    ("preparar_cliente.py", "limites_app_config", 16,
     "delimitar APP_CONFIG contando llaves, no por el literal '};'"),
    ("preparar_subcuentas.py", '"conducta.csv"', 19,
     "la bitacora de conducta se recorta al radio de la subcuenta"),
    ("preparar_subcuentas.py", '"denue.csv"', 19,
     "el indice del DENUE se recorta al radio de la subcuenta"),
    ("preparar_cliente.py", "class ColumnaAusente", 20,
     "recortar por una columna ausente ya no copia el archivo nacional completo"),
    ("preparar_cliente.py", "def filtrar_por_permiso(", 20,
     "conducta.csv y denue.csv se recortan por permiso contra el catalogo del cliente"),
    ("sw.js", "openstreetmap\\.org$", 0,
     "coincidencia de host anclada en el service worker"),
    # Errores 31, 32 y 33. Centinelas de FORMA: cubren el caso de que el
    # bloque FUNCIONAL no corra, que es la leccion del error 20. La propiedad
    # de verdad la miden las sondas del navegador, mas abajo.
    ("index.html", 'tarjeta("Diferencial por litro"', 31,
     "el rotulo de la quinta tarjeta del simulador"),
    ("index.html", 'var enAmbito = ambito === "nacional"', 32,
     "la oracion del patron semanal en el caso nacional"),
    ("index.html", "var esRadio = !!(ref && ref.alcance", 33,
     "el briefing declara el alcance real cuando el radio no alcanza"),
    (".github/workflows/actualizar-datos.yml", 'cron: "0 22 * * *"', 0,
     "segundo intento diario del corte, por el hueco del 9 de diciembre"),
    # Entrega del 21 de diciembre de 2026: lo programado para el 28 de
    # diciembre y el 4 de enero, adelantado. Centinelas de FORMA; la
    # propiedad la miden las sondas del bloque FUNCIONAL.
    ("index.html", "function partirUltimoCorte(", 0,
     "arranque en dos tiempos: pintar con el ultimo corte"),
    ("index.html", "var adelantado = fuentes.length", 0,
     "la descarga del padron arranca en paralelo con el catalogo"),
    ("index.html", "Mapa de centavos del radio", 0,
     "el panel de peldanos de precio del radio"),
    ("index.html", "function vecinoMasCercano(", 0,
     "el competidor mas cercano cuando no hay ninguno en el radio"),
    ("index.html", "@media print", 0,
     "la hoja de impresion, hecha con CSS y sin libreria"),
    ("index.html", "Imprimir / Guardar como PDF", 0,
     "el boton de la hoja, con su texto acordado"),
    ("index.html", "No estima m\u00e1rgenes de terceros ni accede a informaci\u00f3n volum\u00e9trica", 0,
     "el pie obligatorio de la hoja impresa"),
    ("index.html", "sin publicaci\u00f3n", 0,
     "la tendencia declara los dias que faltan en la serie"),
    ("index.html", 'badge__ambito">\u00b7 n=', 0,
     "la muestra de la insignia, visible y no solo en el tooltip"),
    ("index.html", "Percentil dentro del radio de la referencia", 0,
     "las columnas de clasificacion en el CSV del radio"),
    # ---- ERROR 34 (28 de diciembre de 2026) ----
    ("index.html", "var estados = {}, sinUbicSet = {};\n    periodRows().forEach", 34,
     "el rotulo de 'Sin ubicacion' cuenta sobre el corte que el clic entrega"),
    ("index.html", "var pares = {}, sinMuniSet = {};\n    periodRows().forEach", 34,
     "el rotulo de 'Sin municipio' cuenta sobre el corte que el clic entrega"),
    ("index.html", "buildGeoSelects();\n      render();", 34,
     "cambiar de corte reconstruye los selectores geograficos"),
    # ---- ERROR 35 (28 de diciembre de 2026) ----
    ("index.html", "var rows = unicas(rows || []);\n    var prod = state.product;\n    var grupos = {};", 35,
     "renderRegiones colapsa registros a estaciones adentro"),
    ("index.html", "var rows = unicas(rows || []);\n    destroy(\"marcas\");", 35,
     "renderMarcasChart promedia sobre estaciones, no sobre registros"),
]

#  Nota del 16 de noviembre de 2026 (error 24). Se intentó poner
#  "renderRail(scoped())" y "var base = periodRows();" como patrones
#  prohibidos y las dos alertas eran FALSAS: tras el arreglo el llamador
#  puede pasar el conjunto crudo, porque la función llamada lo colapsa
#  adentro —que es justo la forma correcta según el error 21—, y
#  "var base = periodRows();" vive además en otra función. Una cadena
#  prohibida describe una LÍNEA; la propiedad que importa es que ningún
#  CAMINO entregue registros a un panel que cuenta estaciones. Eso lo
#  mide el bloque CAMINOS, más abajo. Prohibir la cadena habría dejado
#  una auditoría que grita lobo, y eso se deja de leer.
NO_DEBE_EXISTIR = [
    ("index.html", "fuente[k].length", 17,
     "contaba registros y los rotulaba estaciones"),
    ("index.html", "n: fuente[k].length", 17,
     "idem"),
    ("xml_a_csv.py", "default=120", 13,
     "recorte del histórico: borraba la serie"),
    ("xml_a_csv.py", "conservar=400", 13,
     "recorte de la bitácora"),
    (".github/workflows/actualizar-datos.yml", "historico-conservar 120", 13,
     "recorte del histórico en el flujo diario"),
    (".github/workflows/actualizar-datos.yml", "movimientos-conservar 400", 13,
     "recorte de la bitácora en el flujo diario"),
    ("index.html", 'tarjeta("Margen proyectado"', 31,
     "llamaba margen a un diferencial de precio, con el costo por litro vacio"),
    ("index.html", 'del mercado en " + etiqueta', 32,
     'producia "el movimiento del mercado en nacional" en el caso de omision'),
    ("index.html", 'competidores en tu radio"', 33,
     "llamaba radio a un universo degradado a municipio, estado o nacional"),
    ("index.html", "Conducta del radio:", 33,
     "idem, en la linea de conducta del briefing"),
    # La hoja de impresion es @media print y nada mas: una libreria de PDF
    # pesaria mas que el tablero y metaria una dependencia de red en una PWA
    # que debe abrir como archivo estatico.
    ("index.html", "html2pdf", 0, "libreria de PDF: la hoja va con @media print"),
    ("index.html", "jsPDF", 0, "idem"),
    # ERROR 34. Los dos selectores geograficos contaban permisos unicos sobre
    # los 7 cortes de la ventana mientras el clic entregaba el corte vigente.
    ("index.html", "var estados = {}, sinUbicSet = {};\n    state.rows.forEach", 34,
     "el rotulo contaba sobre la ventana entera y el clic entregaba un corte"),
    ("index.html", "var pares = {}, sinMuniSet = {};\n    state.rows.forEach", 34,
     "idem, en el selector de municipio"),
    ("index.html", "document.write", 0, "vector de inyección"),
    ("index.html", "eval(", 0, "vector de inyección"),
]


class Reporte(object):
    def __init__(self):
        self.items = []

    def add(self, sev, bloque, titulo, detalle="", err=None):
        self.items.append({"sev": sev, "bloque": bloque, "titulo": titulo,
                           "detalle": detalle, "err": err})

    def por_sev(self, sev):
        return [i for i in self.items if i["sev"] == sev]

    def falla(self):
        return bool(self.por_sev(CRITICO))


def leer(ruta):
    try:
        with io.open(ruta, encoding="utf-8-sig", newline="") as h:
            return h.read()
    except Exception:
        return None


def filas(ruta):
    t = leer(ruta)
    if t is None:
        return None
    return list(csv.DictReader(io.StringIO(t)))


def dia(s):
    a, b, c = s.split("-")
    return datetime.date(int(a), int(b), int(c))


# ─────────────────────────────────────────────────────────────────────
def bloque_estructura(raiz, R):
    """Error 2: el árbol del commit debe ser plano en la raíz."""
    for f in ("index.html", "sw.js", "manifest.json", ".nojekyll",
              "xml_a_csv.py", "preparar_cliente.py"):
        if not os.path.exists(os.path.join(raiz, f)):
            R.add(CRITICO, "Estructura", "Falta %s en la raíz" % f,
                  "GitHub Pages publica desde la raíz; sin este archivo el sitio "
                  "no funciona.", 2)
    wf = os.path.join(raiz, ".github", "workflows", "actualizar-datos.yml")
    if not os.path.exists(wf):
        R.add(CRITICO, "Estructura", "Falta el workflow diario",
              "Sin él no hay corte y la serie deja de acumular.", 2)
    # Carpeta envolvente: un directorio que contenga otro index.html
    for d in os.listdir(raiz):
        p = os.path.join(raiz, d)
        if d in (".git", "clientes", ".github"):
            continue
        if os.path.isdir(p) and os.path.exists(os.path.join(p, "index.html")):
            R.add(ALERTA, "Estructura", "Carpeta envolvente sospechosa: %s/" % d,
                  "El error 2 fue exactamente esto.", 2)
    if not R.por_sev(CRITICO):
        R.add(BIEN, "Estructura", "Árbol plano en la raíz, con workflow")


# ──────────────────────────────────────────────────────────────────
#  SUPERFICIE PUBLICADA — la raíz del repo ES el sitio
#
#  GitHub Pages publica desde la raíz con `.nojekyll`: todo archivo que
#  esté ahí queda servido en la URL pública. Es por eso que el tablero
#  puede pedir `fallback.csv` —y por eso un documento interno dejado en la
#  raíz también se descarga. El 10 de noviembre de 2026 se retiraron tres
#  que llevaban meses publicados: el análisis del competidor, el registro
#  de errores —que narra las fugas de datos de clientes y nombra a un
#  cliente— y las cifras internas. Viven en la base de conocimiento.
#
#  También se retiró una copia inerte de `actualizar-datos.yml` en la
#  raíz: GitHub solo lee `.github/workflows/`, así que esa copia no corría
#  nada y podía divergir en silencio de la que sí corre. Dos archivos con
#  el mismo nombre y distinto contenido es una trampa conocida de este
#  proyecto.
# ──────────────────────────────────────────────────────────────────
NO_PUBLICAR = [
    ("actualizar-datos.yml",
     "copia inerte del flujo: GitHub solo lee .github/workflows/"),
    ("03-ERRORES-RESUELTOS.md",
     "registro interno: narra las fugas de datos y nombra a un cliente"),
    ("01-ESQUEMAS-Y-CIFRAS-VERIFICADAS.md",
     "cifras internas del proyecto"),
    ("CONTRAINTELIGENCIA-SIGNAL-FUELS.md",
     "análisis de un competidor: publicarlo se lo entrega"),
    ("LEEME.md",
     "bitácora de versiones superada por el registro de errores"),
    ("LEEME-ANTES-DE-SUBIR.txt",
     "notas de una entrega ya integrada"),
]


def bloque_publicado(raiz, R):
    hallados = []
    for nombre, porque in NO_PUBLICAR:
        if os.path.exists(os.path.join(raiz, nombre)):
            hallados.append(nombre)
            R.add(ALERTA, "Publicado",
                  "%s volvió a la raíz del repositorio" % nombre,
                  "La raíz se sirve entera en la URL pública. %s. Se retiró el "
                  "10 de noviembre de 2026; si volvió, fue una entrega completa "
                  "que lo reintrodujo." % porque)
    # Cualquier .md o .txt nuevo en la raíz merece una mirada: no se prohibe,
    # se avisa, porque la raíz no es carpeta de notas.
    sueltos = sorted(f for f in os.listdir(raiz)
                     if f.endswith((".md", ".txt"))
                     and f not in ("README.md", "LEEME-ESTA-ENTREGA.txt")
                     and f not in [n for n, _ in NO_PUBLICAR])
    if sueltos:
        R.add(AVISO, "Publicado",
              "%d documento(s) nuevo(s) en la raíz pública" % len(sueltos),
              ", ".join(sueltos) + ". Confirma que deban ser públicos.")
    if not hallados and not sueltos:
        R.add(BIEN, "Publicado",
              "La raíz publicada no trae documentos internos")


def sin_comentarios(t):
    """Quita comentarios /* */ y // de un texto, dejando el codigo.

    Hizo falta el 16 de noviembre de 2026: los centinelas de PATRON
    PROHIBIDO y el bloque CAMINOS dieron dos falsos positivos porque el
    comentario que DOCUMENTA el arreglo del error 24 cita la cadena
    prohibida —"renderRail(scoped())"— y porque el comentario empujaba la
    linea de saneamiento fuera de la ventana que se inspeccionaba. Una
    auditoria que grita lobo se deja de leer: la comprobacion mide codigo,
    no prosa. No es un parser de JS; basta para esto y no toca cadenas con
    http:// porque exige que // abra la linea o venga tras espacio o ';'.
    """
    out = []
    i, n = 0, len(t)
    while i < n:
        if t.startswith("/*", i):
            j = t.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
            continue
        if t.startswith("//", i) and (i == 0 or t[i - 1] in " \t\n;({,="):
            j = t.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
            continue
        out.append(t[i])
        i += 1
    return "".join(out)


def bloque_centinela(raiz, R):
    """Error 18: verificar que las correcciones del registro sigan en el código."""
    cache = {}

    def texto(rel):
        if rel not in cache:
            cache[rel] = leer(os.path.join(raiz, rel)) or ""
        return cache[rel]

    perdidas = 0
    for rel, marca, err, protege in DEBE_EXISTIR:
        t = texto(rel)
        if not t:
            R.add(CRITICO, "Centinela", "No se pudo leer %s" % rel, "", err)
            perdidas += 1
            continue
        if marca not in t:
            R.add(CRITICO, "Centinela",
                  "CORRECCIÓN PERDIDA en %s" % rel,
                  "Falta «%s». Protegía: %s. Es el mecanismo del error 18: una "
                  "entrega completa regresó el archivo a un estado anterior."
                  % (marca, protege), err)
            perdidas += 1
    for rel, marca, err, porque in NO_DEBE_EXISTIR:
        t = sin_comentarios(texto(rel))
        if t and marca in t:
            R.add(CRITICO, "Centinela",
                  "PATRÓN PROHIBIDO reapareció en %s" % rel,
                  "Encontrado «%s». %s" % (marca, porque), err)
            perdidas += 1
    if not perdidas:
        R.add(BIEN, "Centinela",
              "Las %d correcciones del registro siguen en el código"
              % len(DEBE_EXISTIR),
              "y ninguno de los %d patrones prohibidos reapareció."
              % len(NO_DEBE_EXISTIR))


def bloque_series(raiz, R):
    """Regla 1.2 y error 13: las series acumuladas son irrecuperables."""
    h = filas(os.path.join(raiz, "historico.csv"))
    if h is None:
        R.add(CRITICO, "Series", "No se pudo leer historico.csv",
              "Es la memoria larga del proyecto.", 13)
    else:
        f = sorted({r["Fecha"] for r in h})
        if not f:
            R.add(CRITICO, "Series", "historico.csv sin fechas", "", 13)
        else:
            if f[0] != SERIE_ARRANCA:
                R.add(CRITICO, "Series",
                      "El histórico YA NO arranca el %s" % SERIE_ARRANCA,
                      "Arranca el %s. Se perdieron días irrecuperables: la CNE no "
                      "republica series. Restaurar desde el historial de commits."
                      % f[0], 13)
            hue = [(f[i-1], f[i]) for i in range(1, len(f))
                   if (dia(f[i]) - dia(f[i-1])).days != 1]
            if hue:
                R.add(ALERTA, "Series",
                      "%d hueco(s) en el histórico" % len(hue),
                      "; ".join("%s → %s" % x for x in hue[:6]), 13)
            atraso = (HOY - dia(f[-1])).days
            if atraso > 2:
                R.add(CRITICO, "Series",
                      "El histórico lleva %d días sin actualizarse" % atraso,
                      "Última fecha %s. Revisa GitHub Actions." % f[-1], 3)
            if not hue and f[0] == SERIE_ARRANCA and atraso <= 2:
                R.add(BIEN, "Series",
                      "Histórico completo: %d fechas, %s → %s, sin huecos"
                      % (len(f), f[0], f[-1]))

    m = filas(os.path.join(raiz, "movimientos.csv"))
    if m is None:
        R.add(ALERTA, "Series", "No se pudo leer movimientos.csv", "", 13)
    else:
        f = sorted({r["Fecha"] for r in m})
        if f and f[0] != BITACORA_ARRANCA:
            R.add(CRITICO, "Series",
                  "La bitácora YA NO arranca el %s" % BITACORA_ARRANCA,
                  "Arranca el %s." % f[0], 13)
        elif f:
            falt = []
            cur = dia(f[0])
            while cur <= dia(f[-1]):
                if cur.isoformat() not in f:
                    falt.append(cur.isoformat())
                cur = datetime.date.fromordinal(cur.toordinal() + 1)
            R.add(AVISO if falt else BIEN, "Series",
                  "Bitácora: %d fechas, %s → %s" % (len(f), f[0], f[-1]),
                  ("Días sin registro: " + ", ".join(falt)) if falt else "")
        # Horizonte de tamaño: GitHub rechaza archivos de más de 100 MB
        mb = os.path.getsize(os.path.join(raiz, "movimientos.csv")) / 1048576.0
        if mb > 60:
            R.add(ALERTA, "Series",
                  "movimientos.csv pesa %.1f MB" % mb,
                  "GitHub rechaza archivos de más de 100 MB. Toca archivar por año.")


def bloque_padron(raiz, R):
    """Salud del corte del día y de las cifras que el tablero publica."""
    fb = filas(os.path.join(raiz, "fallback.csv"))
    if fb is None:
        R.add(CRITICO, "Padrón", "No se pudo leer fallback.csv", "", 1)
        return
    cortes = sorted({r["Fecha"] for r in fb})
    ult = cortes[-1] if cortes else None
    if not ult:
        R.add(CRITICO, "Padrón", "fallback.csv sin fechas", "", 1)
        return
    atraso = (HOY - dia(ult)).days
    if atraso > 2:
        R.add(CRITICO, "Padrón", "El corte lleva %d días sin publicar" % atraso,
              "Último: %s. Revisa que el workflow no esté fallando." % ult, 3)
    noconsec = [(cortes[i-1], cortes[i]) for i in range(1, len(cortes))
                if (dia(cortes[i]) - dia(cortes[i-1])).days != 1]
    if noconsec:
        R.add(ALERTA, "Padrón",
              "La ventana tiene cortes no consecutivos",
              "; ".join("%s → %s" % x for x in noconsec) +
              ". La dinámica y la conducta descartan esos pares, pero conviene "
              "saber por qué faltó el día.", 15)

    U = [r for r in fb if r["Fecha"] == ult]
    est = len({r["Permiso CRE"] for r in U})
    R.add(BIEN, "Padrón",
          "Corte %s · %s estaciones · %d cortes · %s registros"
          % (ult, "{:,}".format(est), len(cortes), "{:,}".format(len(fb))))

    # Error 4: si la marca deja de estar vacía, es noticia y cambia el producto
    conmarca = sum(1 for r in fb if (r.get("Marca") or "").strip())
    if conmarca:
        R.add(AVISO, "Padrón",
              "La columna Marca YA NO está vacía: %d de %d registros"
              % (conmarca, len(fb)),
              "Si la CNE empezó a publicar bandera, se puede reactivar el "
              "análisis por marca. Verificar antes de prometerlo.", 4)

    # Error 1: huella estadística contra datos sintéticos
    dec = collections.Counter()
    vals = []
    for r in U:
        v = (r.get("Regular") or "").strip()
        if not v:
            continue
        try:
            x = float(v)
        except ValueError:
            continue
        vals.append(x)
        dec[int(round(x * 100)) % 100] += 1
    if vals:
        top = sum(c for d, c in dec.items() if d in (99, 0, 49, 50, 89, 90, 95, 9, 19, 29))
        pct = 100.0 * top / len(vals)
        distintos = len(dec)
        # El disparador es SOLO la concentración. Con casi 14,000 estaciones
        # es normal que aparezcan 99 de los 100 decimales posibles; lo que
        # delata un archivo generado al azar es que los precios NO se amontonen
        # en .99, .49 y .00. Una primera versión de esta auditoría alertaba por
        # la variedad y marcaba como sintético el padrón real: una auditoría
        # que grita lobo se deja de leer, que es peor que no tenerla.
        if pct < 25:
            R.add(CRITICO, "Padrón",
                  "fallback.csv parece sintético",
                  "Solo %.1f%% de los precios terminan en valores comerciales y hay "
                  "%d decimales distintos. Los precios reales se amontonan en .99, "
                  ".49 y .00. Es la huella del error 1." % (pct, distintos), 1)
        else:
            R.add(BIEN, "Padrón",
                  "Huella de precios reales: %.1f%% en terminaciones comerciales, "
                  "%d decimales distintos" % (pct, distintos))
        mn, mx = min(vals), max(vals)
        if mn < 15.0:
            R.add(ALERTA, "Padrón", "Precio bajo el piso de depuración: $%.2f" % mn,
                  "El filtro descarta bajo $15.00. Si la franja fronteriza bajó por "
                  "política fiscal, hay que revisar el umbral antes de culpar a la fuente.")
        R.add(AVISO, "Padrón", "Regular del corte: $%.2f – $%.2f" % (mn, mx))

    # Cruce con el catálogo (regla 1.3: la llave es place_id)
    cat = filas(os.path.join(raiz, "catalogo_estaciones.csv"))
    if cat:
        pid = [r.get("Place ID") for r in cat]
        if len(set(pid)) != len(pid):
            R.add(ALERTA, "Padrón", "Place ID duplicados en el catálogo",
                  "%d filas, %d place_id únicos" % (len(pid), len(set(pid))), 3)
        fuera = 0
        for r in cat:
            try:
                la, lo = float(r["Lat"]), float(r["Lon"])
            except (TypeError, ValueError):
                continue
            if not (14.0 <= la <= 33.0 and -118.5 <= lo <= -86.0):
                fuera += 1
        # El error 10 dejó 85 estaciones en (0,0): condición conocida y
        # manejada por la caja envolvente. Solo interesa si CAMBIA.
        BASE_FUERA = 85
        if fuera > BASE_FUERA * 1.3:
            R.add(ALERTA, "Padrón",
                  "Subieron las coordenadas fuera de México: %d (antes ~%d)"
                  % (fuera, BASE_FUERA),
                  "El tablero las anula, pero un salto sugiere que la fuente cambió.", 10)
        elif fuera:
            R.add(AVISO, "Padrón",
                  "%d coordenadas fuera de la caja de México, dentro de lo esperado"
                  % fuera, "", 10)


def bloque_codigo(raiz, R):
    """Errores 9 y 17: llamadas huérfanas y documentación a la deriva."""
    t = leer(os.path.join(raiz, "index.html"))
    if not t:
        return
    bloques = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", t, re.S)
    # Solo el bloque de la aplicación. Leaflet, Chart.js y PapaParse van
    # embebidos en sus propios <script> y sus métodos internos (_drawDataset,
    # _computeLabelItems…) aparecían como 434 llamadas huérfanas. Ese ruido
    # es la forma en que un reporte semanal se vuelve inútil.
    propios = [b for b in bloques if "renderCompetencia" in b or "function render()" in b]
    js = "\n".join(propios) if propios else ""
    if not js:
        R.add(ALERTA, "Código", "No se encontró el bloque de la aplicación",
              "La auditoría de llamadas huérfanas no pudo correr.", 9)
        return

    definidas = set(re.findall(r"function\s+([A-Za-z_$][\w$]*)\s*\(", js))
    definidas |= set(re.findall(r"(?:var|let|const)\s+([A-Za-z_$][\w$]*)\s*=\s*function", js))
    definidas |= set(re.findall(r"(?:var|let|const)\s+([A-Za-z_$][\w$]*)\s*=\s*\(", js))
    llamadas = set(re.findall(r"(?<![\w.$])([a-z_$][\w$]{3,})\s*\(", js))
    nativas = set("""if for while switch catch return typeof function new delete void
        parseInt parseFloat isNaN isFinite decodeURI encodeURI setTimeout setInterval
        clearTimeout clearInterval require import fetch alert confirm prompt Number
        String Boolean Array Object Promise Date Math JSON console document window
        localStorage sessionStorage navigator location history addEventListener
        removeEventListener querySelector querySelectorAll getElementById forEach
        toLocaleString toFixed charCodeAt indexOf lastIndexOf includes startsWith
        endsWith replace split join slice splice concat filter reduce some every
        sort reverse push pop shift unshift keys values entries assign create
        hasOwnProperty toString valueOf bind call apply catch then finally resolve
        reject all race map set get has add clear delete size trim toUpperCase
        toLowerCase padStart padEnd repeat match matchAll search test exec
        getAttribute setAttribute removeAttribute appendChild removeChild
        createElement createTextNode insertBefore cloneNode contains closest
        preventDefault stopPropagation requestAnimationFrame
        cancelAnimationFrame getComputedStyle scrollIntoView focus blur
        normalize from isArray stringify parse floor ceil round abs min max pow
        sqrt random sign log exp cos sin atan2 asin acos""".split())
    huerfanas = sorted(c for c in llamadas - definidas - nativas
                       if not c.startswith("_"))
    # Solo las que de verdad parecen del proyecto: se usan y no se definen
    sospechosas = [c for c in huerfanas
                   if re.search(r"(?<![\w.$])%s\s*\(" % re.escape(c), js)
                   and c not in ("constructor", "super")]
    if len(sospechosas) > 25:
        R.add(AVISO, "Código",
              "%d identificadores llamados sin definición local" % len(sospechosas),
              "Casi todos son métodos de librería. Revisión manual si crece de golpe.", 9)
    else:
        for c in sospechosas[:10]:
            R.add(ALERTA, "Código", "Posible llamada huérfana: %s()" % c,
                  "Confirma que exista o que venga de Leaflet/Chart.js/PapaParse.", 9)
        if not sospechosas:
            R.add(BIEN, "Código", "Sin llamadas huérfanas detectadas")

    # Error 17: el README no debe describir una arquitectura muerta
    # El README puede nombrar la arquitectura vieja PARA DECIR que ya no existe
    # («No hay styles.css, app.js ni config.js: se consolidaron aquí»). Esa
    # mención es correcta y no debe alertar: una auditoría que castiga la
    # documentación honesta empuja a borrarla. Solo cuenta la mención que
    # presenta lo viejo como vigente.
    rd = leer(os.path.join(raiz, "README.md")) or ""
    NIEGA = ("no hay", "ya no", "retirad", "retiró", "se eliminó", "histórico",
             "vencid", "anterior", "consolidaron", "dejó de", "(retirada)",
             "no se usa", "nota de revisión")
    MUERTO = ("app.js", "styles.css", "config.js", "Apps Script",
              "Google Sheets", "inferirUbicacion", "MARCAS_COMPETENCIA")

    # La revisión es CONSCIENTE DE SECCIONES: un encabezado marcado como
    # histórico o retirado exime a todo su cuerpo hasta el siguiente
    # encabezado del mismo nivel o superior. Documentar lo que se retiró es
    # correcto y útil; lo que no se vale es presentarlo como vigente.
    muertos = []
    exenta_hasta = 0          # nivel de encabezado que abrió la exención
    for i, ln in enumerate(rd.split("\n"), 1):
        bajo = ln.lower()
        enc = re.match(r"(#{1,6})\s", ln)
        if enc:
            nivel = len(enc.group(1))
            if any(x in bajo for x in NIEGA):
                exenta_hasta = nivel          # abre sección histórica
            elif exenta_hasta and nivel <= exenta_hasta:
                exenta_hasta = 0              # la cierra
        if exenta_hasta:
            continue
        if any(x in bajo for x in NIEGA):
            continue
        for m in MUERTO:
            if m in ln:
                muertos.append("%s (línea %d)" % (m, i))
    if muertos:
        R.add(ALERTA, "Código", "El README describe arquitectura que ya no existe",
              "Presenta como vigente: " + ", ".join(muertos[:6]) +
              ". Dos auditorías externas ya reportaron defectos inexistentes por esto.", 17)

    R.add(AVISO, "Código", "index.html pesa %.0f KB"
          % (os.path.getsize(os.path.join(raiz, "index.html")) / 1024.0),
          "Es una PWA que debe abrir como archivo estático; vigila que no crezca sin razón.")


def bloque_clientes(raiz, R):
    """Error 16: las instancias no deben quedar con el bloque duplicado."""
    base = os.path.join(raiz, "clientes")
    if not os.path.isdir(base):
        R.add(AVISO, "Clientes", "No hay carpeta clientes/")
        return
    n = 0
    for dirpath, _dirnames, filenames in os.walk(base):
        if "index.html" not in filenames:
            continue
        n += 1
        t = leer(os.path.join(dirpath, "index.html")) or ""
        rel = os.path.relpath(dirpath, raiz)
        if t.count('<script id="app"') != 1:
            R.add(CRITICO, "Clientes",
                  "%s tiene %d bloques <script id=\"app\">" % (rel, t.count('<script id="app"')),
                  "La página queda rota. Es el error 16.", 16)
        if t.count("window.APP_CONFIG =") != 1:
            R.add(CRITICO, "Clientes",
                  "%s tiene %d definiciones de window.APP_CONFIG"
                  % (rel, t.count("window.APP_CONFIG =")), "", 16)
        if "function unicas(" not in t:
            R.add(AVISO, "Clientes",
                  "%s trae código anterior al último cambio" % rel,
                  "El paso «Regenerar las instancias» del flujo diario lo propaga "
                  "en el próximo corte. Solo es ALERTA si sigue igual pasados dos "
                  "días: ahí el paso está fallando.", 18)
    R.add(BIEN if n else AVISO, "Clientes", "%d instancia(s) revisada(s)" % n)


def bloque_flujo(raiz, R):
    """Que el flujo diario no recorte nada y commitee lo que genera."""
    wf = leer(os.path.join(raiz, ".github", "workflows", "actualizar-datos.yml")) or ""
    if not wf:
        return
    for arg, err in (("--historico-conservar 0", 13), ("--movimientos-conservar 0", 13)):
        if arg not in wf:
            R.add(CRITICO, "Flujo", "El workflow NO pasa %s" % arg,
                  "Sin esto el corte diario recorta una serie irrecuperable.", err)
    # Todo archivo que el ETL genera debe estar en el git add
    gen = re.findall(r"--(?:conducta|reporte|historico|movimientos)\s+([\w.]+\.csv)", wf)
    m = re.search(r"git add ([^\n]+)", wf)
    agregados = m.group(1) if m else ""
    for g in set(gen):
        if g not in agregados:
            R.add(CRITICO, "Flujo", "%s se genera pero no se commitea" % g,
                  "El `git add` del workflow no lo incluye: el archivo se "
                  "regenera cada día y nunca llega al sitio.", 2)
    if "--conservar 7" not in wf:
        R.add(AVISO, "Flujo", "La ventana del padrón no es de 7 cortes",
              "Si cambió, las cifras de la base de conocimiento quedan vencidas.")


def bloque_git(raiz, R):
    """Última corrida y ritmo de publicación."""
    try:
        out = subprocess.check_output(
            ["git", "-C", raiz, "log", "-1", "--format=%ad|%s", "--date=iso"],
            stderr=subprocess.DEVNULL).decode("utf-8", "replace").strip()
        fecha, msg = out.split("|", 1)
        R.add(BIEN, "Repositorio", "Último commit: %s" % msg.strip(),
              fecha.strip())
    except Exception:
        R.add(AVISO, "Repositorio", "Sin historial git disponible",
              "La auditoría corrió sobre una copia sin .git")


# ─────────────────────────────────────────────────────────────────────
#  SINTAXIS — que todo lo que se publica al menos COMPILE
#
#  La auditoría anterior verificaba que los parches existieran pero nunca
#  comprobaba que el código corriera. Un `index.html` con un error de
#  sintaxis pasa todos los centinelas y deja el sitio en blanco.
# ─────────────────────────────────────────────────────────────────────
def _hay(cmd):
    try:
        subprocess.check_output([cmd, "--version"], stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def bloque_sintaxis(raiz, R):
    import tempfile
    # --- Python: TODOS los .py del repositorio, no solo los que se tocan ---
    pys = sorted(f for f in os.listdir(raiz) if f.endswith(".py"))
    malos = []
    for f in pys:
        r = subprocess.run([sys.executable, "-I", "-m", "py_compile",
                            os.path.join(raiz, f)],
                           capture_output=True)
        if r.returncode:
            malos.append((f, r.stderr.decode("utf-8", "replace")[-200:]))
    for f, e in malos:
        R.add(CRITICO, "Sintaxis", "%s no compila" % f, e)
    if pys and not malos:
        R.add(BIEN, "Sintaxis", "Los %d scripts de Python compilan" % len(pys),
              ", ".join(pys))

    # --- YAML del workflow ---
    wf = os.path.join(raiz, ".github", "workflows", "actualizar-datos.yml")
    if os.path.exists(wf):
        try:
            import yaml
            with io.open(wf, encoding="utf-8") as h:
                d = yaml.safe_load(h)
            pasos = list(d["jobs"].values())[0]["steps"]
            R.add(BIEN, "Sintaxis", "El workflow es YAML válido",
                  "%d pasos" % len(pasos))
        except ImportError:
            R.add(AVISO, "Sintaxis", "Sin PyYAML: no se validó el workflow")
        except Exception as e:
            R.add(CRITICO, "Sintaxis", "El workflow no es YAML válido",
                  str(e)[:200], 2)

    # --- manifest.json ---
    mf = os.path.join(raiz, "manifest.json")
    if os.path.exists(mf):
        try:
            with io.open(mf, encoding="utf-8") as h:
                man = json.load(h)
            faltan = [i.get("src") for i in man.get("icons", [])
                      if i.get("src") and not os.path.exists(os.path.join(raiz, i["src"]))]
            if faltan:
                R.add(ALERTA, "Sintaxis", "El manifest declara iconos que no existen",
                      ", ".join(str(x) for x in faltan), 7)
            else:
                R.add(BIEN, "Sintaxis", "manifest.json válido, con sus iconos")
        except Exception as e:
            R.add(CRITICO, "Sintaxis", "manifest.json inválido", str(e)[:160], 7)

    # --- JavaScript: index.html raíz y cada instancia de cliente ---
    if not _hay("node"):
        R.add(AVISO, "Sintaxis", "Sin node: no se validó el JavaScript",
              "En el runner de Actions node sí está; en otros entornos puede faltar.")
        return
    objetivos = [("index.html", os.path.join(raiz, "index.html"))]
    base = os.path.join(raiz, "clientes")
    if os.path.isdir(base):
        for dp, _dn, fn in os.walk(base):
            if "index.html" in fn:
                objetivos.append((os.path.relpath(dp, raiz),
                                  os.path.join(dp, "index.html")))
    fallos = 0
    tmp = tempfile.mkdtemp(prefix="aud-js-")
    for etq, ruta in objetivos:
        t = leer(ruta)
        if not t:
            continue
        bloques = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", t, re.S)
        for k, b in enumerate(bloques):
            f = os.path.join(tmp, "b%d.js" % k)
            with io.open(f, "w", encoding="utf-8") as h:
                h.write(b)
            r = subprocess.run(["node", "--check", f], capture_output=True)
            if r.returncode:
                fallos += 1
                R.add(CRITICO, "Sintaxis",
                      "JavaScript inválido en %s (bloque %d de %d)"
                      % (etq, k + 1, len(bloques)),
                      r.stderr.decode("utf-8", "replace")[:220])
    if not fallos:
        R.add(BIEN, "Sintaxis",
              "JavaScript válido en %d página(s)" % len(objetivos))


# ─────────────────────────────────────────────────────────────────────
#  REFERENCIAS — que no haya 404 esperando al primer visitante
# ─────────────────────────────────────────────────────────────────────
def bloque_referencias(raiz, R):
    t = leer(os.path.join(raiz, "index.html")) or ""
    faltan = []
    # Archivos de datos declarados en la configuración
    for m in re.finditer(r'([A-Z_]+_CSV|HISTORY_CSV|XLSX\w*)\s*:\s*"([^"]+)"', t):
        ref = m.group(2).strip()
        if not ref or ref.startswith("http"):
            continue
        if not os.path.exists(os.path.join(raiz, ref)):
            faltan.append((m.group(1), ref))
    for llave, ref in faltan:
        R.add(CRITICO, "Referencias", "%s apunta a un archivo que no existe" % llave,
              "«%s». El tablero pedirá un 404 en cada carga." % ref, 11)

    # Precarga del service worker: todo lo que lista debe existir
    sw = leer(os.path.join(raiz, "sw.js")) or ""
    m = re.search(r"(?:CASCARON|SHELL|PRECACHE|ARCHIVOS)\s*=\s*\[(.*?)\]", sw, re.S)
    if m:
        refs = re.findall(r'"([^"]+)"', m.group(1))
        perdidos = [r_ for r_ in refs
                    if not r_.startswith("http") and r_ not in ("./", "/", "")
                    and not os.path.exists(os.path.join(raiz, r_.lstrip("./")))]
        if perdidos:
            R.add(CRITICO, "Referencias",
                  "El service worker precarga archivos que no existen",
                  ", ".join(perdidos) + ". La instalación del worker falla entera "
                  "si un archivo del cascarón da 404.", 11)
        else:
            R.add(BIEN, "Referencias",
                  "Los %d archivos del cascarón del service worker existen" % len(refs))
    if not faltan:
        R.add(BIEN, "Referencias", "Sin referencias rotas en la configuración")


# ─────────────────────────────────────────────────────────────────────
#  COHERENCIA ENTRE ARCHIVOS
#
#  Cada CSV por separado puede estar bien y el conjunto estar mal: que la
#  conducta hable de permisos que el catálogo no conoce, o que el reporte
#  de mercado tenga menos fechas que el histórico.
# ─────────────────────────────────────────────────────────────────────
def bloque_coherencia(raiz, R):
    cat = filas(os.path.join(raiz, "catalogo_estaciones.csv"))
    if not cat:
        return
    permisos = {(r.get("Permiso CRE") or "").strip() for r in cat}

    cd = filas(os.path.join(raiz, "conducta.csv"))
    if cd is not None:
        huerf = [r["Permiso CRE"] for r in cd
                 if (r.get("Permiso CRE") or "").strip() not in permisos]
        if huerf:
            R.add(ALERTA, "Coherencia",
                  "conducta.csv tiene %d permisos que el catálogo no conoce" % len(huerf),
                  "Ejemplos: " + ", ".join(huerf[:3]) +
                  ". El panel de conducta no los va a poder cruzar.")
        else:
            R.add(BIEN, "Coherencia",
                  "conducta.csv: los %d permisos existen en el catálogo" % len(cd))

    h = filas(os.path.join(raiz, "historico.csv"))
    rm = filas(os.path.join(raiz, "reporte_mercado.csv"))
    if h and rm:
        fh = {r["Fecha"] for r in h}
        fr = {r["Fecha"] for r in rm}
        falt = sorted(fh - fr)
        if falt:
            R.add(ALERTA, "Coherencia",
                  "reporte_mercado.csv tiene %d fechas menos que el histórico" % len(falt),
                  "Faltan: " + ", ".join(falt[:5]) +
                  ". Los dos los escribe el mismo corte: si uno se quedó atrás, "
                  "una corrida falló a medias.", 13)
        else:
            R.add(BIEN, "Coherencia",
                  "Histórico y reporte de mercado comparten las %d fechas" % len(fh))
        # Los percentiles ya deben venir en el reporte
        if rm and "P25" not in rm[0]:
            R.add(ALERTA, "Coherencia",
                  "reporte_mercado.csv no trae las columnas de percentiles",
                  "El ETL vigente las escribe; si faltan, el archivo es de una "
                  "versión anterior.")

    # Error 22: el cruce del DENUE se hizo por cercania y colgaba un mismo
    # establecimiento de varios permisos (303 sobre 611, el 5.7%), asi que el
    # tablero rotulaba una estacion con el nombre de su vecina. La comprobacion
    # mide el archivo ENTREGADO, no lee la constante del generador: cada
    # establecimiento debe pertenecer a un solo permiso.
    dn = filas(os.path.join(raiz, "denue.csv"))
    if dn:
        grupos = collections.defaultdict(list)
        for r in dn:
            nom = (r.get("Nombre comercial") or "").strip()
            if not nom:
                continue        # sin nombre no hay nada que atribuir mal
            grupos[(nom, (r.get("Direccion") or "").strip(),
                    (r.get("CP") or "").strip())].append(r.get("Permiso CRE"))
        multi = {k: v for k, v in grupos.items() if len(v) > 1}
        afectados = sum(len(v) for v in multi.values())
        # El INEGI publica alguna ficha repetida, asi que un punado es normal;
        # lo que delata un cruce por cercania sin asignacion unica son cientos.
        if afectados > 25:
            R.add(ALERTA, "Coherencia",
                  "denue.csv: %d establecimiento(s) colgado(s) de varios permisos"
                  % len(multi),
                  "%d permisos afectados. El tablero rotularia una estacion con el "
                  "nombre de su vecina. Regenera denue.csv con asignacion unica "
                  "(construir_denue_csv.py). Es el error 22." % afectados, 22)
        else:
            R.add(BIEN, "Coherencia",
                  "denue.csv: asignacion unica (%d permiso(s) en fichas repetidas "
                  "del INEGI)" % afectados)
        # La distancia del cruce queda escrita en el archivo: es auditable.
        met = []
        for r in dn:
            try:
                met.append(int(r.get("Metros") or 0))
            except ValueError:
                pass
        if met:
            met.sort()
            R.add(AVISO, "Coherencia",
                  "denue.csv: cruce a %d m de mediana, %d m el p90, %d m el maximo"
                  % (met[len(met) // 2], met[int(len(met) * 0.9)], met[-1]))

    fb = filas(os.path.join(raiz, "fallback.csv"))
    if fb and permisos:
        ult = max(r["Fecha"] for r in fb)
        U = [r for r in fb if r["Fecha"] == ult]
        sin = [r["Permiso CRE"] for r in U
               if (r.get("Permiso CRE") or "").strip() not in permisos]
        pct = 100.0 * len(sin) / len(U) if U else 0
        if pct > 1.0:
            R.add(ALERTA, "Coherencia",
                  "%d de %d registros del corte no cruzan con el catálogo (%.2f%%)"
                  % (len(sin), len(U), pct),
                  "Históricamente son ~5 con prefijo PLACE/. Un salto significa "
                  "que la llave place_id dejó de resolver.", 3)
        else:
            R.add(BIEN, "Coherencia",
                  "Cruce con el catálogo: %d sin equivalencia de %d (%.2f%%)"
                  % (len(sin), len(U), pct))


# ─────────────────────────────────────────────────────────────────────
#  FUNCIONAL — abrir el sitio y comprobar que los números cuadran
#
#  Esto es lo que faltaba. Los bloques anteriores verifican que los
#  parches existan y que los archivos compilen; ninguno comprobaba que el
#  producto FUNCIONE ni que lo que muestra en pantalla coincida con lo que
#  dicen los CSV. Un tablero puede pasar todos los centinelas y mostrar
#  una cifra equivocada, que es exactamente el daño que importa: el
#  cliente puede descargar el mismo padrón y comprobarlo.
#
#  Cada cifra se recalcula aquí en Python, por separado, y se compara con
#  la que el navegador pintó. Si no coinciden, es CRÍTICO.
#
#  Necesita node, playwright y Chromium. Donde no estén —el runner de
#  GitHub Actions, por ejemplo— el bloque se declara omitido en vez de
#  fingir que pasó.
# ─────────────────────────────────────────────────────────────────────
SONDA_JS = r"""
import { chromium } from 'playwright';
const PUERTO = process.argv[2];
const out = { errores: [], faltantes: [], csp: [], datos: {} };
const _exe = process.env.CHROMIUM_BIN;
const b = await chromium.launch(_exe ? { executablePath: _exe } : {});
const p = await b.newPage({ viewport: { width: 1440, height: 1200 } });
/* Para censar marcadores hay que tener la instancia de Leaflet: se envuelve
   L.map antes de que el tablero la llame. Es la unica forma de contar lo que
   el mapa DIBUJA en vez de lo que el codigo dice que dibuja (error 21). */
await p.addInitScript(() => {
  window.__mapas = [];
  const esperar = setInterval(() => {
    if (window.L && L.map && !L.map.__env) {
      const orig = L.map;
      const env = function () { const m = orig.apply(this, arguments); window.__mapas.push(m); return m; };
      env.__env = true; Object.assign(env, orig); L.map = env;
      clearInterval(esperar);
    }
  }, 10);
});
p.on('pageerror', e => out.errores.push(String(e.message).slice(0, 200)));
p.on('response', r => {
  if (r.status() === 404) {
    const u = new URL(r.url()).pathname;
    if (!/tile|openstreetmap/.test(u)) out.faltantes.push(u);
  }
});
p.on('console', m => {
  const t = m.text();
  if (/Content Security Policy|Refused to/i.test(t)) out.csp.push(t.slice(0, 160));
});
const T = async s => { try { return (await p.innerText(s)).replace(/\s+/g, ' ').trim(); }
                       catch (e) { return null; } };
try {
  await p.goto('http://127.0.0.1:' + PUERTO + '/index.html',
               { waitUntil: 'load', timeout: 120000 });
  await p.waitForTimeout(9000);
  await p.click('#consentOk').catch(() => {});

  // Un corte concreto: el más reciente del selector
  const periodos = await p.$$eval('#periodSelect option', o => o.map(x => x.value));
  const corte = periodos.filter(v => v)[0] || '';
  if (corte) { await p.selectOption('#periodSelect', corte); await p.waitForTimeout(3500); }
  out.datos.corte = corte;
  out.datos.tabla_corte = await T('#tableCount');
  out.datos.tope_corte  = await T('#topeNote');
  out.datos.tope_tarjetas = await p.$$eval('#topeCards .tope__card',
      e => e.map(x => x.innerText.replace(/\s+/g, ' ').trim())).catch(() => []);
  out.datos.operador = await T('#compNote');

  // ERROR 25. El conteo que promete cada chip de plaza debe ser el que el clic
  // entrega. Se mide el numero impreso y su destino (municipio + estado), y
  // Python lo recalcula contra fallback.csv. No se lee ninguna constante.
  out.datos.plazas = await p.$$eval('#plazasBar button', bs => bs.map(x => ({
    muni: x.getAttribute('data-plaza') || '',
    estado: x.getAttribute('data-plaza-estado') || '',
    etq: (x.textContent || '').replace(/\s+/g, ' ').trim(),
    n: Number(((x.querySelector('.plaza__n') || {}).textContent || '')
              .replace(/[^0-9]/g, '') || '0')
  }))).catch(() => []);

  // ERROR 25 y P4 en la comparativa: las etiquetas que el grafico pinto y el
  // n que el eje declara. El piso se lee del SUBTITULO —lo que la pantalla
  // afirma— no de PISO_COMPARA.
  out.datos.compare = await p.evaluate(() => {
    const cv = document.getElementById('chartCompare');
    const ch = cv && window.Chart && window.Chart.getChart
      ? window.Chart.getChart(cv) : null;
    if (!ch) return null;
    return {
      etiquetas: (ch.data.labels || []).map(String),
      ejes: ((ch.scales.y || {}).ticks || []).map(t => String(t.label)),
      sub: ((document.getElementById('compareSub') || {}).textContent || '')
             .replace(/\s+/g, ' ').trim()
    };
  }).catch(() => null);

  // El radio, que es donde vivió el fallo
  await p.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; }));
  await p.waitForTimeout(500);
  await p.fill('#vecSearch', 'Guadalajara');
  await p.waitForTimeout(2200);
  const ops = await p.$$eval('#vecStation option', o => o.slice(0, 2).map(x => x.value));
  if (ops.length) {
    out.datos.vec_permiso = ops[0];
    await p.selectOption('#vecStation', ops[0]);
    await p.waitForTimeout(2200);
    out.datos.vec_corte = await p.$$eval('#vecResumen .vec__dato',
        e => e.map(x => x.innerText.replace(/\s+/g, ' ').trim()));
  }

  // Todos los periodos: el radio DEBE dar lo mismo
  await p.selectOption('#periodSelect', '');
  await p.waitForTimeout(4000);
  out.datos.tabla_todos = await T('#tableCount');
  if (ops.length) {
    await p.fill('#vecSearch', 'Guadalajara');
    await p.waitForTimeout(2000);
    await p.selectOption('#vecStation', ops[0]).catch(() => {});
    await p.waitForTimeout(2200);
    out.datos.vec_todos = await p.$$eval('#vecResumen .vec__dato',
        e => e.map(x => x.innerText.replace(/\s+/g, ' ').trim()));
  }

  // ERROR 26 / P6. El conteo del Explorador debe declarar su denominador
  // cuando el buscador esta activo. Se mide el rotulo que el usuario lee.
  await p.fill('#search', 'zzzqnoexisteninguna');
  await p.waitForTimeout(2200);
  out.datos.tabla_busqueda = await T('#tableCount');
  await p.fill('#search', '');
  await p.waitForTimeout(1800);

  // ERROR 27. El n que imprime la clasificacion por percentiles. Se leen los
  // tooltips de la tabla y Python los compara contra el padron: ninguno puede
  // declarar mas estaciones que las que existen. Mide la propiedad, no la linea.
  out.datos.clasif_n = await p.$$eval('#tbody [data-tip-body]', e => e
    .map(x => x.getAttribute('data-tip-body') || '')
    .map(s => { const m = /\(([\d,]+) estaciones\)/.exec(s); return m ? Number(m[1].replace(/,/g, '')) : null; })
    .filter(x => x !== null)).catch(() => []);

  // ERROR 28. La fila vigente de una estacion es la del corte MAS RECIENTE.
  // Python elige una estacion que SI cambio de precio en la ventana y la pasa
  // por VEC_PERMISO; el panel del radio debe dar el mismo "tu precio" con un
  // corte seleccionado y con todos los periodos. Una estacion que no cambio de
  // precio no prueba nada: por eso la elige Python, no la sonda.
  const vp = process.env.VEC_PERMISO || '';
  if (vp) {
    const tu = async () => {
      const ds = await p.$$eval('#vecResumen .vec__dato',
        e => e.map(x => x.innerText.replace(/\s+/g, ' ').trim())).catch(() => []);
      const h = ds.find(x => /TU PRECIO/i.test(x)) || '';
      const m = /\$\s*([\d.]+)/.exec(h);
      return m ? Number(m[1]) : null;
    };
    await p.selectOption('#periodSelect', '');
    await p.waitForTimeout(3500);
    await p.fill('#vecSearch', vp);
    await p.waitForTimeout(2500);
    await p.selectOption('#vecStation', vp).catch(() => {});
    await p.waitForTimeout(2500);
    out.datos.vec_precio_todos = await tu();
    if (corte) {
      await p.selectOption('#periodSelect', corte);
      await p.waitForTimeout(3500);
      await p.fill('#vecSearch', vp);
      await p.waitForTimeout(2500);
      await p.selectOption('#vecStation', vp).catch(() => {});
      await p.waitForTimeout(2500);
      out.datos.vec_precio_corte = await tu();
    }
  }

  // La dinámica SÍ debe seguir viendo los varios cortes
  await p.click('[data-prof="dinamica"]').catch(() => {});
  await p.waitForTimeout(3000);
  out.datos.dinamica = await T('#dinCortes');

  // Paneles que no pueden quedar vacíos
  for (const [k, sel] of [['kpis', '#dinKpis'], ['conducta', '#condCards'],
                          ['tope', '#topeCards'], ['competencia', '#compCards']]) {
    const t = await T(sel);
    out.datos['vacio_' + k] = !t || t.length < 3;
  }

  // Tema claro/oscuro: el error 5 dejó las gráficas ilegibles
  const antes = out.errores.length;
  await p.click('#btnTema').catch(async () => { await p.click('[data-tema]').catch(() => {}); });
  await p.waitForTimeout(2500);
  out.datos.tema_rompe = out.errores.length > antes;

  // Privacidad y consentimiento
  await p.click('#btnPrivacidad').catch(() => {});
  await p.waitForTimeout(800);
  out.datos.aviso_abre = await p.isVisible('#avisoModal').catch(() => false);
  await p.keyboard.press('Escape').catch(() => {});
  await p.waitForTimeout(600);

  // ERROR 29. La insignia de precio clasifica a la estacion contra SU radio.
  // Python elige estaciones que comparten numero de vecinos con otra de clase
  // distinta —el caso que PUEDE fallar, leccion del error 28— y aqui se lee la
  // insignia que el usuario ve. Si la cache de bandas no identifica el
  // universo, lo que sale en pantalla es el vecindario de otra estacion.
  const bperms = (process.env.BANDA_PERMISOS || '').split('|').filter(Boolean);
  out.datos.banda_insignias = [];
  for (const perm of bperms) {
    await p.fill('#search', perm);
    await p.waitForTimeout(520);
    const ins = await p.evaluate(() => {
      const tr = document.querySelectorAll('#tbody tr');
      if (tr.length !== 1) return { n: tr.length, clase: null };
      let cl = 'banda';
      tr[0].querySelectorAll('.cell-station .badge').forEach(function (x) {
        const m = /badge--(justo|alto|riesgo)/.exec(x.className);
        if (m) cl = m[1];
      });
      return { n: 1, clase: cl };
    }).catch(() => ({ n: -1, clase: null }));
    out.datos.banda_insignias.push({ permiso: perm, n: ins.n, clase: ins.clase });
  }
  await p.fill('#search', '');
  await p.waitForTimeout(1200);

  // ERROR 30. Un control de navegacion tambien hace una promesa numerica
  // (error 25). Se mide lo que ENTREGA el clic contra lo que dice la opcion,
  // y se exige que una plaza entregue UNA sola entidad.
  out.datos.geo = [];
  const opsM = await p.$$eval('#municipioSelect option',
    e => e.map(x => ({ t: x.textContent.trim(), v: x.value })));
  const opsE = await p.$$eval('#estadoSelect option',
    e => e.map(x => ({ t: x.textContent.trim(), v: x.value })));
  out.datos.geo_opciones = { municipio: opsM.length, estado: opsE.length };
  const medirGeo = async (o, sel, pedido) => {
    await p.selectOption(sel, o.v).catch(() => {});
    await p.waitForTimeout(2600);
    const cuenta = await T('#tableCount');
    const plazas = await p.$$eval('#tbody tr td:nth-child(3)',
      e => Array.from(new Set(e.map(x => (x.innerText.split('\n')[0] || '').trim()))));
    out.datos.geo.push({ etiqueta: o.t, valor: pedido || o.v, opcion: o.v,
                         cuenta: cuenta, plazas: plazas });
    await p.selectOption('#estadoSelect', '').catch(() => {});
    await p.waitForTimeout(1700);
  };
  for (const v of (process.env.MUNI_PRUEBA || '').split('|').filter(Boolean)) {
    /* El valor correcto es (estado)»(municipio). Si el selector solo ofrece el
       NOMBRE —que es justo el error 30a— se sondea esa opcion igual: una
       comprobacion que se salta el caso roto reporta en verde (error 20). */
    const suelto = v.split('\u00BB').slice(1).join('\u00BB');
    const o = opsM.find(x => x.v === v) || opsM.find(x => x.v === suelto);
    if (o) await medirGeo(o, '#municipioSelect', v);
  }
  const oSinM = opsM.find(x => /^Sin municipio/.test(x.t));
  if (oSinM) await medirGeo(oSinM, '#municipioSelect');
  const oSinE = opsE.find(x => /^Sin ubicaci/.test(x.t));
  if (oSinE) await medirGeo(oSinE, '#estadoSelect');
  // ARRANQUE EN DOS TIEMPOS. Se miden los dos relojes que importan: cuando
  // el Explorador muestra un numero, y cuando el selector ofrece todos los
  // cortes. No se compara contra una constante: se publican los dos tiempos
  // para ver la deriva semana con semana.
  out.datos.arranque = await p.evaluate(() => {
    const t = performance.getEntriesByType('navigation')[0];
    return t ? Math.round(t.domContentLoadedEventEnd) : null;
  }).catch(() => null);
  out.datos.cortes_selector = await p.$$eval('#periodSelect option', o => o.length).catch(() => 0);

  // MAPA DE CENTAVOS. La suma de los peldanos TIENE que dar el numero de
  // competidores del radio: es el conteo que este proyecto ha equivocado seis
  // veces. Python lo recalcula contra fallback.csv.
  try {
    await p.evaluate(() => { const d = document.getElementById('vecPanel'); if (d) d.open = true; });
    await p.waitForTimeout(500);
    if (process.env.VEC_CENTAVOS) {
      await p.fill('#vecSearch', process.env.VEC_CENTAVOS);
      await p.waitForTimeout(1500);
    }
    const opv = await p.$$eval('#vecStation option', o => o.map(x => x.value).filter(Boolean));
    if (opv.length) { await p.selectOption('#vecStation', opv[0]); await p.waitForTimeout(1800); }
  } catch (e) {}
  out.datos.centavos = await p.evaluate(() => {
    const pasos = Array.from(document.querySelectorAll('#vecResumen .cent__step'));
    if (!pasos.length) return null;
    let suma = 0, mios = 0;
    pasos.forEach(x => {
      const n = (x.querySelector('.cent__n') || {}).textContent || '';
      if (/^\d+$/.test(n.trim())) suma += Number(n.trim());
      if (x.className.indexOf('--mio') > -1) mios++;
    });
    const comp = (document.querySelector('#vecResumen .vec__dato:nth-child(2) b') || {}).textContent || '';
    return { peldanos: pasos.length, suma: suma, marcados: mios,
             competidores: Number(String(comp).replace(/[^0-9]/g, '') || '0') };
  }).catch(() => null);

  // HOJA DE IMPRESION. Se pone el atributo, se emula el medio `print` y se
  // comprueba lo unico que importa: que SOLO quede el panel elegido y que el
  // pie obligatorio este. Una hoja que arrastre el resto del tablero no es
  // una hoja, y el pie es una promesa que sale impresa de la oficina.
  out.datos.hoja = await (async () => {
    try {
      /* Se entra POR EL BOTON, que es el unico camino real: el encabezado y
         el pie los arma `prepararHoja` en el clic. La primera version de esta
         sonda ponia el atributo a mano, saltandose ese paso, y reporto un
         critico por un pie vacio que ningun usuario veria jamas. Una
         auditoria que grita lobo se deja de leer, asi que se arregla la
         comprobacion, no se baja el umbral.
         `window.print` se sustituye para que no abra el dialogo del sistema;
         lo demas del camino corre igual. */
      await p.evaluate(() => { window.print = function () { window.__imprimio = true; }; });
      await p.click('#vecImprimir');
      await p.waitForTimeout(900);
      out.datos.hoja_boton = await p.evaluate(() => !!window.__imprimio);
      /* El propio codigo quita el atributo al terminar -si no, el tablero se
         quedaria en blanco en pantalla-, asi que para medir el aislamiento se
         vuelve a poner. El encabezado y el pie ya quedaron escritos. */
      await p.evaluate(() => document.body.setAttribute('data-print', 'vec'));
      await p.emulateMedia({ media: 'print' });
      await p.waitForTimeout(400);
      const r = await p.evaluate(() => {
        const vis = [];
        document.querySelectorAll('.wrap > *').forEach(el => {
          if (getComputedStyle(el).display !== 'none') vis.push(el.id || el.tagName);
        });
        const pie = (document.getElementById('hojaPieTexto') || {}).textContent || '';
        const enc = (document.getElementById('hojaMeta') || {}).textContent || '';
        return { visibles: vis, pie: pie, enc: enc,
                 topbar: getComputedStyle(document.querySelector('.topbar')).display };
      });
      await p.emulateMedia({ media: 'screen' });
      await p.evaluate(() => document.body.removeAttribute('data-print'));
      return r;
    } catch (e) {
      try { await p.emulateMedia({ media: 'screen' }); } catch (e2) {}
      return null;
    }
  })();

  // COORDENADA COMPARTIDA (error 23). Python manda las coordenadas que de
  // verdad comparten dos o mas estaciones en el corte de hoy; la sonda se
  // acerca a cada una y censa. Debe haber UN marcador y su globo tiene que
  // nombrarlas todas: la de abajo no puede quedar inalcanzable.
  out.datos.compartidas = await (async () => {
    const spec = process.env.COORDS_COMPARTIDAS || '';
    if (!spec) return null;
    const casos = spec.split('|').filter(Boolean).map(x => x.split(';'));
    const res = [];
    for (const c of casos) {
      const la = Number(c[0]), lo = Number(c[1]), esperados = Number(c[2]);
      const r = await p.evaluate(([la, lo]) => {
        const m = window.__mapas && window.__mapas[0];
        if (!m) return null;
        m.setView([la, lo], 17);
        return new Promise(ok => setTimeout(() => {
          let marcas = 0, permisos = {};
          m.eachLayer(l => {
            if (!l.getLatLng || !l.getRadius) return;
            const ll = l.getLatLng();
            if (Math.abs(ll.lat - la) > 0.0005 || Math.abs(ll.lng - lo) > 0.0005) return;
            marcas++;
            const pop = l.getPopup() ? String(l.getPopup().getContent()) : '';
            (pop.match(/PL\/\d+\/EXP\/ES\/\d+/g) || []).forEach(x => { permisos[x] = 1; });
          });
          ok({ marcas: marcas, permisos: Object.keys(permisos).length });
        }, 2200));
      }, [la, lo]).catch(() => null);
      if (r) res.push({ la: la, lo: lo, esperados: esperados, marcas: r.marcas, permisos: r.permisos });
    }
    return res;
  })();

  // ERROR 31 (14 dic 2026). La quinta tarjeta del simulador llamaba "Margen
  // proyectado" a (precio simulado - precio de hoy). El defecto SOLO existe
  // con el campo de costo VACIO, que es el estado inicial del panel: hay que
  // vaciarlo a proposito. Se leen los rotulos que el navegador PINTO, con la
  // clase real .sim__card-label. La primera version de esta sonda uso
  // .sim__label -que no existe- y reporto VERDE sobre el archivo roto: el
  // error 20 dentro de la comprobacion escrita para cerrar el error 31.
  try {
    await p.evaluate(() => { const d = document.getElementById('simPanel'); if (d) d.open = true; });
    await p.waitForTimeout(600);
    const ops = await p.$$eval('#simStation option', o => o.map(x => x.value).filter(Boolean));
    if (ops.length) {
      await p.selectOption('#simStation', ops[0]);
      await p.waitForTimeout(1400);
      await p.fill('#simCosto', '').catch(() => {});
      await p.waitForTimeout(1400);
      out.datos.sim_rotulos = await p.$$eval('.sim__card-label',
        e => e.map(x => (x.textContent || '').replace(/\s+/g, ' ').trim()));
    }
  } catch (e) { out.datos.sim_rotulos = null; }

  // ERROR 32 (14 dic 2026). La oracion del patron semanal imprimia la misma
  // variable como elemento de lista y dentro de una frase preposicional. Se
  // lee la ORACION pintada, no el codigo que la arma: una auditoria que solo
  // verifica cifras deja pasar todo lo que el tablero DICE.
  out.datos.patron_frase = await T('#dinSemanaNota');

  // ERROR 35 (28 dic 2026). La pestana "Por region" de Quien es Quien rotula
  // ESTACIONES una columna que, con "todos los periodos", traia los registros
  // de los 7 cortes: 96,379 donde hay 13,772. Se mide con el selector en
  // "todos los periodos", que es el unico escenario donde el defecto existe:
  // una sonda que se queda en el corte de omision reporta verde sobre el
  // archivo roto, que es el error 20. El techo es lo que entrega el
  // Explorador en ese mismo estado; un panel no puede contar mas estaciones
  // que el padron cargado.
  out.datos.regiones = await (async () => {
    try {
      const antes = await p.$eval('#periodSelect', e => e.value);
      await p.selectOption('#periodSelect', '');
      await p.waitForTimeout(3200);
      await p.click('[data-prof="regiones"]').catch(() => {});
      await p.waitForTimeout(2200);
      const suma = await p.$$eval('#regResumen tr', tr => tr.reduce((a, x) => {
        const c = x.cells && x.cells[1] ? x.cells[1].innerText.replace(/[^0-9]/g, '') : '';
        return a + (c ? Number(c) : 0);
      }, 0));
      const tabla = await T('#tableCount');
      await p.click('[data-prof="marcas"]').catch(() => {});
      await p.selectOption('#periodSelect', antes);
      await p.waitForTimeout(2600);
      return { suma: suma, tabla: tabla };
    } catch (e) { return null; }
  })();

  // ERROR 33 (21 dic 2026). Con una estacion SIN un solo vecino dentro del
  // radio, universoLocal() cae a municipio o estado; el briefing seguia
  // diciendo "competidores en tu radio" y recomendaba, en pesos, bajar para
  // "entrar al top 3" de ese universo. Python elige la estacion midiendo las
  // distancias: la sonda no puede saber cual no tiene vecinos. Pagina nueva,
  // para no contaminar las demas mediciones con estaciones propias.
  const mp = process.env.MI_PERMISO || '';
  if (mp) {
    try {
      const p2 = await b.newPage({ viewport: { width: 1440, height: 1200 } });
      p2.on('pageerror', e => out.errores.push('BRIEF: ' + String(e.message).slice(0, 180)));
      await p2.addInitScript(k => {
        try { localStorage.setItem('combustibles:mis-estaciones', JSON.stringify([k])); } catch (e) {}
      }, mp);
      await p2.goto('http://127.0.0.1:' + PUERTO + '/index.html',
                    { waitUntil: 'load', timeout: 120000 });
      await p2.waitForTimeout(9000);
      await p2.click('#consentOk').catch(() => {});
      await p2.waitForTimeout(3000);
      out.datos.brief_permiso = mp;
      out.datos.brief_lineas = await p2.$$eval('#briefingBody .briefing__linea',
        e => e.map(x => (x.textContent || '').replace(/\s+/g, ' ').trim()));
      await p2.close();
    } catch (e) { out.datos.brief_lineas = null; }
  }
} catch (e) {
  out.errores.push('SONDA: ' + String(e.message).slice(0, 200));
}
await b.close();
console.log('###JSON###' + JSON.stringify(out));
"""


def _num(txt):
    """Primer entero con separadores de miles que aparezca en el texto."""
    if not txt:
        return None
    m = re.search(r"(\d[\d,]*)", txt.replace(" ", " "))
    return int(m.group(1).replace(",", "")) if m else None


def _bin_chromium():
    """Ruta al ejecutable de Chromium, o None para que playwright lo resuelva.

    Antes el valor de omisión era "/opt/pw-browsers/chromium", que en esta
    imagen es una CARPETA: os.path.exists() devolvía verdadero, el bloque
    se daba por ejecutable y el navegador fallaba al arrancar con un
    executablePath que no es un binario. Si la variable no apunta a un
    archivo ejecutable, es mejor no pasarla.
    """
    v = os.environ.get("CHROMIUM_BIN")
    if v and os.path.isfile(v) and os.access(v, os.X_OK):
        return v
    for c in ("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome",):
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def _dir_playwright(raiz):
    """Carpeta node_modules que contiene playwright.

    Antes esto era una lista fija de tres rutas. En una sesión donde
    playwright viene instalado global —/opt/npm-tools, por ejemplo— la
    lista no acertaba y el bloque FUNCIONAL, que es el único que
    recalcula lo que el navegador pintó, se declaraba omitido y el
    reporte salía en verde. Es la lección del error 20: una
    comprobación que no se ejecuta reporta igual que una que pasa.
    Ahora se le pregunta a node dónde resuelve el módulo.
    """
    cands = ["/home/claude/merge/node_modules", "/home/claude/patches/node_modules",
             os.path.join(raiz, "node_modules")]
    for extra in (os.environ.get("NODE_PATH") or "").split(os.pathsep):
        if extra:
            cands.append(extra)
    try:
        r = subprocess.run(["node", "-e",
                            "process.stdout.write(require.resolve('playwright'))"],
                           capture_output=True, timeout=30)
        ruta = r.stdout.decode("utf-8", "replace").strip()
        if ruta:
            d = ruta
            while d and d != os.path.dirname(d):
                d = os.path.dirname(d)
                if os.path.basename(d) == "node_modules":
                    cands.insert(0, d)
                    break
    except Exception:
        pass
    for cand in cands:
        if os.path.isdir(os.path.join(cand, "playwright")):
            return cand
    return None


def bloque_funcional(raiz, R):
    import shutil
    import socket
    import tempfile
    import threading

    chromium = _bin_chromium()
    if not _hay("node"):
        R.add(AVISO, "Funcional", "Bloque omitido: falta node",
              "Se verificó el código y los datos, NO que el sitio funcione. "
              "En la sesión del lunes sí corre.")
        return
    pw = _dir_playwright(raiz)
    if not pw:
        R.add(AVISO, "Funcional", "Bloque omitido: falta playwright",
              "Instálalo con `npm i playwright` para que la auditoría abra el sitio.")
        return

    # Servidor local sobre una copia del repo
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    puerto = s.getsockname()[1]
    s.close()
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(puerto)],
                           cwd=raiz, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
    tmp = tempfile.mkdtemp(prefix="aud-func-")
    try:
        import time
        time.sleep(2)
        js = os.path.join(tmp, "sonda.mjs")
        with io.open(js, "w", encoding="utf-8") as h:
            h.write(SONDA_JS)
        env = dict(os.environ)
        env["NODE_PATH"] = pw
        # ERROR 28. Se elige en Python una estacion que SI cambio de precio entre
        # el primer corte de la ventana y el ultimo: una que no cambio no prueba
        # nada, y la sonda no puede saber cual es. Es la misma tecnica del error
        # 25 —la comprobacion mide la propiedad, no la linea—.
        try:
            _fb = filas(os.path.join(raiz, "fallback.csv")) or []
            _pri, _ult = {}, {}
            for _r in _fb:
                _k = (_r.get("Permiso CRE") or "").strip()
                if _k not in _pri:
                    _pri[_k] = _r
                if _k not in _ult or _r["Fecha"] > _ult[_k]["Fecha"]:
                    _ult[_k] = _r
            for _k in _pri:
                try:
                    _a = float(_pri[_k]["Regular"])
                    _b = float(_ult[_k]["Regular"])
                except (TypeError, ValueError, KeyError):
                    continue
                if abs(_a - _b) > 0.0001:
                    env["VEC_PERMISO"] = _k
                    break
        except Exception:
            pass
        # ERROR 29 y 30. Python elige los casos: la sonda no puede saber cual
        # estacion comparte numero de vecinos con otra de clase distinta, ni
        # cual municipio es homonimo. Quien elige el caso de prueba tiene que
        # saber que propiedad esta probando.
        try:
            _muestra = _muestra_bandas(raiz)
            if _muestra:
                env["BANDA_PERMISOS"] = "|".join(x[0] for x in _muestra)
        except Exception:
            _muestra = []
        try:
            _plazas = _plazas_homonimas(raiz)
            if _plazas:
                env["MUNI_PRUEBA"] = "|".join(x[0] for x in _plazas)
        except Exception:
            _plazas = []
        # ERROR 33. Python mide las distancias y elige una estacion SIN un solo
        # vecino dentro del radio y que ademas NO este en los tres lugares mas
        # baratos de su universo degradado: si estuviera, el briefing tomaria la
        # rama "ya estas en el top 3" y la sonda no probaria nada (error 20).
        try:
            _sv = _estacion_sin_vecinos(raiz)
            if _sv:
                env["MI_PERMISO"] = _sv
        except Exception:
            _sv = None
        # Error 23. Python manda las coordenadas que HOY comparten dos o mas
        # estaciones: la cifra se mueve con el padron y no se escribe fija en
        # ningun lado (ni en un comentario del tablero, que es donde envejecio).
        try:
            _cc = _coords_compartidas(raiz)
            if _cc:
                env["COORDS_COMPARTIDAS"] = "|".join(
                    "%s;%s;%d" % (a, b, c) for (a, b, c) in _cc[:4])
        except Exception:
            _cc = []
        # Mapa de centavos: se sondea sobre una estacion con MUCHOS vecinos,
        # que es donde el conteo puede equivocarse. Una con dos competidores
        # no prueba nada.
        try:
            _vc = _estacion_con_muchos_vecinos(raiz)
            if _vc:
                env["VEC_CENTAVOS"] = _vc
        except Exception:
            _vc = None
        if chromium:
            env["CHROMIUM_BIN"] = chromium
        else:
            env.pop("CHROMIUM_BIN", None)
        # node resuelve los imports desde el directorio del script
        os.symlink(pw, os.path.join(tmp, "node_modules"))
        r = subprocess.run(["node", js, str(puerto)], capture_output=True,
                           env=env, timeout=300, cwd=tmp)
        salida = r.stdout.decode("utf-8", "replace")
        if "###JSON###" not in salida:
            R.add(ALERTA, "Funcional", "La sonda del navegador no devolvió resultado",
                  (r.stderr.decode("utf-8", "replace")[-240:] or salida[-240:]))
            return
        d = json.loads(salida.split("###JSON###", 1)[1].strip())
    except Exception as e:
        R.add(ALERTA, "Funcional", "No se pudo abrir el sitio",
              "%s: %s" % (type(e).__name__, str(e)[:180]))
        return
    finally:
        srv.terminate()
        shutil.rmtree(tmp, ignore_errors=True)

    # ---- errores del navegador ----
    if d["errores"]:
        R.add(CRITICO, "Funcional", "%d error(es) de JavaScript en el sitio"
              % len(d["errores"]), " | ".join(d["errores"][:3]))
    else:
        R.add(BIEN, "Funcional", "El sitio carga sin un solo error de JavaScript")
    if d["faltantes"]:
        R.add(ALERTA, "Funcional", "Archivos que el navegador pidió y no existen",
              ", ".join(sorted(set(d["faltantes"]))[:6]), 11)
    otras = [c for c in d["csp"] if "frame-ancestors" not in c]
    if otras:
        R.add(ALERTA, "Funcional", "La política de seguridad bloqueó algo",
              " | ".join(otras[:2]))

    dat = d["datos"]
    vacios = [k[6:] for k in dat if k.startswith("vacio_") and dat[k]]
    if vacios:
        R.add(CRITICO, "Funcional", "Paneles vacíos en pantalla: %s" % ", ".join(vacios),
              "Renderizaron sin contenido. Un panel en blanco es peor que ausente.")
    if dat.get("tema_rompe"):
        R.add(CRITICO, "Funcional", "Cambiar de tema produce errores de JavaScript",
              "Es el error 5: hay que destruir las instancias de Chart.js.", 5)
    elif "tema_rompe" in dat:
        R.add(BIEN, "Funcional", "El cambio de tema no rompe las gráficas")
    if dat.get("aviso_abre"):
        R.add(BIEN, "Funcional", "El aviso de privacidad abre desde el pie")
    else:
        R.add(ALERTA, "Funcional", "No se pudo abrir el aviso de privacidad",
              "Es obligatorio por LFPDPPP y es lo que un cliente corporativo audita.")

    # ---- LA PRUEBA QUE IMPORTA: la pantalla contra los CSV ----
    fb = filas(os.path.join(raiz, "fallback.csv"))
    if not fb:
        return
    corte = dat.get("corte") or max(r["Fecha"] for r in fb)
    U = [r for r in fb if r["Fecha"] == corte]
    est_real = len({(r.get("Permiso CRE") or "").strip() for r in U})
    est_pantalla = _num(dat.get("tabla_corte"))
    if est_pantalla is None:
        R.add(ALERTA, "Funcional", "No se pudo leer el conteo de la tabla")
    elif est_pantalla != est_real:
        R.add(CRITICO, "Funcional",
              "La tabla miente: muestra %s estaciones y el padrón tiene %s"
              % ("{:,}".format(est_pantalla), "{:,}".format(est_real)),
              "Corte %s. Recalculado en Python contra fallback.csv. Es la clase "
              "de fallo de los errores 6, 15 y 18." % corte, 18)
    else:
        R.add(BIEN, "Funcional",
              "La tabla coincide con el padrón: %s estaciones en el corte %s"
              % ("{:,}".format(est_real), corte))

    # Cumplimiento del tope, recalculado aparte
    prod, tope = "Regular", 24.00
    vals = [round(float(r[prod]) * 100) for r in U if (r.get(prod) or "").strip()]
    if vals and dat.get("tope_tarjetas"):
        tc = round(tope * 100)
        n = len(vals)
        fuera = sum(1 for x in vals if x > tc)
        justo = sum(1 for x in vals if x == tc)
        esperado = {
            "cumple": round((n - fuera - justo) / float(n) * 1000) / 10.0,
            "justo": round(justo / float(n) * 1000) / 10.0,
            "fuera": round(fuera / float(n) * 1000) / 10.0,
        }
        vistos = []
        for t in dat["tope_tarjetas"]:
            m = re.search(r"(\d+\.\d)%", t)
            if m:
                vistos.append(float(m.group(1)))
        if len(vistos) == 3:
            esp = [esperado["cumple"], esperado["justo"], esperado["fuera"]]
            if any(abs(a - b) > 0.15 for a, b in zip(vistos, esp)):
                R.add(CRITICO, "Funcional",
                      "El panel del tope no cuadra con el padrón",
                      "Pantalla %s · recalculado %s (cumple/justo/fuera, %s)"
                      % (vistos, esp, prod), 18)
            else:
                R.add(BIEN, "Funcional",
                      "El panel del tope cuadra: %s%% cumple, %s%% justo, %s%% fuera"
                      % tuple(esp))

    # Paridad del radio entre un corte y todos los periodos
    a = dat.get("vec_corte") or []
    b = dat.get("vec_todos") or []
    if a and b:
        na = _num(" ".join(x for x in a if "COMPETIDORES" in x.upper()))
        nb = _num(" ".join(x for x in b if "COMPETIDORES" in x.upper()))
        if na is not None and nb is not None:
            if na != nb:
                R.add(CRITICO, "Funcional",
                      "El radio cambia con el selector de periodo: %d contra %d"
                      % (na, nb),
                      "Con un corte da %d competidores y con «Todos los periodos» %d. "
                      "Es el error 18: se están contando registros, no estaciones."
                      % (na, nb), 18)
            else:
                R.add(BIEN, "Funcional",
                      "El radio da %d competidores con un corte y con todos los "
                      "periodos" % na)

    # La dinámica, en cambio, SÍ debe ver varios cortes
    din = dat.get("dinamica") or ""
    nd = _num(din)
    if nd is not None and nd < 2:
        R.add(CRITICO, "Funcional",
              "La dinámica dejó de ver varios cortes",
              "Dice «%s». Mide el movimiento ENTRE cortes: con uno solo no mide "
              "nada. Alguien le pasó el conjunto colapsado." % din, 15)
    elif nd is not None:
        R.add(BIEN, "Funcional", "La dinámica sigue viendo varios cortes", din)

    # ------------------------------------------------------------------
    #  ERROR 25 · un grupo geografico se identifica por (estado, municipio),
    #  no por el nombre.
    #
    #  Hallado el 23 de noviembre de 2026. renderCompare y plazasTop
    #  agrupaban por el NOMBRE del municipio. En el corte del 22 de
    #  noviembre, 104 nombres existen en dos o mas entidades y arrastran
    #  3,323 estaciones: la barra de "Juarez" promediaba Ciudad Juarez,
    #  Chihuahua ($19.21) con Juarez, Nuevo Leon ($23.97) y pintaba $20.16,
    #  que no es ninguna de las dos plazas. El chip de plaza prometia 232
    #  estaciones y el clic entregaba 185.
    #
    #  Igual que el bloque SUBCUENTAS, esto NO lee una constante: mide el
    #  numero que la pantalla imprime y lo recalcula contra fallback.csv.
    #  Un centinela de cadena no habria servido — la leccion del error 24.
    # ------------------------------------------------------------------
    porPlaza, porNombre = {}, {}
    for r in U:
        mun = (r.get("Municipio") or "").strip()
        edo = (r.get("Estado") or "").strip()
        per = (r.get("Permiso CRE") or "").strip()
        if not mun or mun == "No especificado":
            continue
        porPlaza.setdefault((edo, mun), set()).add(per)
        porNombre.setdefault(mun, set()).add(edo)

    chips = dat.get("plazas") or []
    malas = []
    for c in chips:
        mun, edo, n = c.get("muni") or "", c.get("estado") or "", c.get("n") or 0
        real = len(porPlaza.get((edo, mun), set()))
        if real and n != real:
            malas.append("%s/%s: el chip dice %s y el clic entrega %s"
                         % (mun, edo or "?", "{:,}".format(n), "{:,}".format(real)))
    if malas:
        R.add(CRITICO, "Funcional",
              "El conteo de %d chip(s) de plaza no es el que su clic entrega"
              % len(malas),
              " | ".join(malas[:3]) + ". Se agrupó por nombre de municipio sin "
              "el estado: los homónimos se suman y el clic filtra uno solo.", 25)
    elif chips:
        R.add(BIEN, "Funcional",
              "Los %d chips de plaza prometen el parque que su clic entrega"
              % len(chips))

    colisionados = {m for m, edos in porNombre.items() if len(edos) > 1}
    cmpd = dat.get("compare") or {}
    etqs = cmpd.get("etiquetas") or []
    ambiguas = [e for e in etqs if e in colisionados]
    if ambiguas:
        R.add(CRITICO, "Funcional",
              "La comparativa pinta %d barra(s) con un nombre de municipio que "
              "existe en varias entidades" % len(ambiguas),
              "Sin el estado, la barra promedia plazas distintas: %s. "
              "Es el error 25." % ", ".join(sorted(ambiguas)[:4]), 25)
    elif etqs:
        R.add(BIEN, "Funcional",
              "Las %d barras de la comparativa identifican una plaza sin "
              "ambigüedad" % len(etqs),
              "%d nombre(s) de municipio del corte existen en dos o más "
              "entidades." % len(colisionados))

    # ------------------------------------------------------------------
    #  ERROR 26 / P6 · el conteo del Explorador declara su denominador.
    # ------------------------------------------------------------------
    tb = dat.get("tabla_busqueda")
    if tb is not None:
        if "que pasan el filtro" not in tb and "que pasa el filtro" not in tb:
            R.add(ALERTA, "Funcional",
                  "El conteo del Explorador no declara su denominador con el "
                  "buscador activo",
                  "Dice «%s». Con una busqueda sin coincidencias un «0 estaciones "
                  "listadas» se lee como un padron vacio. Es P6." % tb[:90], 26)
        else:
            R.add(BIEN, "Funcional",
                  "El conteo del Explorador declara su denominador con el "
                  "buscador activo", tb[:90])

    # ------------------------------------------------------------------
    #  ERROR 27 · el n de la clasificacion por percentiles cuenta ESTACIONES.
    #
    #  universoLocal() reconstruia su universo con periodRows() crudo en la
    #  rama de alcance degradado: factor 7.00 exacto. El tooltip decia
    #  "(6,843 estaciones)" en Jalisco, donde hay 978. No se lee ninguna
    #  constante: se compara el numero impreso contra el padron.
    # ------------------------------------------------------------------
    ns = [x for x in (dat.get("clasif_n") or []) if x]
    if ns:
        tope_est = len({(r.get("Permiso CRE") or "").strip() for r in fb})
        altos = sorted(x for x in ns if x > tope_est)
        if altos:
            R.add(CRITICO, "Funcional",
                  "La clasificacion declara hasta %s estaciones y el padron "
                  "entero tiene %s" % ("{:,}".format(altos[-1]),
                                       "{:,}".format(tope_est)),
                  "%d tooltip(s) por encima del padron. universoLocal esta "
                  "contando registros: es el error 27." % len(altos), 27)
        else:
            R.add(BIEN, "Funcional",
                  "Los %d n de la clasificacion caben en el padron (maximo %s "
                  "de %s estaciones)"
                  % (len(ns), "{:,}".format(max(ns)), "{:,}".format(tope_est)))

    # ------------------------------------------------------------------
    #  ERROR 29 · la insignia de precio es la del radio de ESA estacion.
    #
    #  La llave de bandaCache era "etiqueta|producto|n" y en alcance radio la
    #  etiqueta es la misma cadena para todo el pais. Dos estaciones con el
    #  mismo numero de vecinos compartian banda. No se lee ninguna constante:
    #  se compara la insignia que el navegador pinto contra el percentil que
    #  Python calcula sobre el radio real de esa estacion.
    # ------------------------------------------------------------------
    ins = dat.get("banda_insignias") or []
    esperado = dict(_muestra or [])
    if ins and esperado:
        malas, leidas = [], 0
        for it in ins:
            if it.get("n") != 1 or not it.get("clase"):
                continue
            leidas += 1
            esp = esperado.get(it["permiso"])
            if esp and esp != it["clase"]:
                malas.append("%s: pantalla %s, su radio dice %s"
                             % (it["permiso"], it["clase"], esp))
        if malas:
            R.add(CRITICO, "Funcional",
                  "%d de %d insignias de precio no corresponden al radio de su "
                  "estacion" % (len(malas), leidas),
                  "La cache de bandas esta devolviendo el vecindario de otra "
                  "estacion: es el error 29. " + " | ".join(malas[:3]), 29)
        elif leidas:
            R.add(BIEN, "Funcional",
                  "Las %d insignias sondeadas corresponden al radio de su propia "
                  "estacion" % leidas,
                  "Casos elegidos en Python entre los que comparten numero de "
                  "vecinos con otra estacion de clase distinta.")

    # ------------------------------------------------------------------
    #  ERROR 35 · la pestana "Por region" contaba registros bajo el rotulo
    #  ESTACIONES con "todos los periodos" seleccionado. El techo no es una
    #  constante: es lo que el Explorador entrega en ese mismo estado.
    # ------------------------------------------------------------------
    reg = dat.get("regiones")
    if reg and reg.get("suma"):
        techo = _num(reg.get("tabla") or "")
        suma = int(reg["suma"])
        if techo and suma > techo:
            R.add(CRITICO, "Funcional",
                  "La pestana «Por region» cuenta %s bajo el rotulo ESTACIONES"
                  % "{:,}".format(suma),
                  "El Explorador entrega %s estaciones en el mismo estado del "
                  "tablero («todos los periodos»). Un panel no puede contar mas "
                  "estaciones que el padron cargado: esta sumando los registros "
                  "de los cortes. Es el factor 7 de los errores 6, 15, 18, 21, "
                  "22, 24, 26, 27 y 30." % "{:,}".format(techo), 35)
        elif techo:
            R.add(BIEN, "Funcional",
                  "Las 8 regiones suman %s estaciones con «todos los periodos», "
                  "dentro de las %s del Explorador"
                  % ("{:,}".format(suma), "{:,}".format(techo)),
                  "Medido con el selector en «todos los periodos», que es el "
                  "unico estado donde el error 35 existe.")

    # ------------------------------------------------------------------
    #  ERROR 30 · los selectores geograficos prometen un numero y entregan otro.
    #
    #  (a) el municipio se identificaba por su NOMBRE: "Juarez" entregaba las
    #      232 estaciones de cuatro entidades. (b) las etiquetas contaban
    #      REGISTROS: "Sin ubicacion (147)" para 21 estaciones.
    #  Se mide lo que entrega el clic, nunca la constante que lo nombra.
    # ------------------------------------------------------------------
    geo = dat.get("geo") or []
    if geo:
        try:
            _sin_edo, _sin_mun = _sin_geo(raiz)
        except Exception:
            _sin_edo = _sin_mun = None
        cuenta_py = {}
        try:
            for clave, n in (_plazas or []):
                cuenta_py[clave] = n
        except Exception:
            pass
        mezcla, descuadre = [], []
        for g in geo:
            n_entregado = _num(g.get("cuenta") or "")
            etq = g.get("etiqueta") or ""
            plazas = [x for x in (g.get("plazas") or []) if x]
            m = re.search(r"\(([\d,]+)", etq)
            n_etq = int(m.group(1).replace(",", "")) if m else None
            if g.get("valor") in cuenta_py and n_entregado is not None:
                if n_entregado != cuenta_py[g["valor"]]:
                    descuadre.append("«%s» entrega %s estaciones y esa plaza "
                                     "tiene %d en el padron"
                                     % (etq, n_entregado, cuenta_py[g["valor"]]))
                if len(set(plazas)) > 1:
                    mezcla.append("%s entrega %d plazas distintas: %s"
                                  % (etq, len(set(plazas)), ", ".join(sorted(set(plazas))[:3])))
            elif n_etq is not None and n_entregado is not None and n_etq != n_entregado:
                descuadre.append("la opcion dice %s y el clic entrega %s"
                                 % ("{:,}".format(n_etq), "{:,}".format(n_entregado)))
            if etq.startswith("Sin ubicaci") and _sin_edo is not None and n_entregado not in (None, _sin_edo):
                descuadre.append("«%s» entrega %s y el padron tiene %d sin estado"
                                 % (etq, n_entregado, _sin_edo))
            if etq.startswith("Sin municipio") and _sin_mun is not None and n_entregado not in (None, _sin_mun):
                descuadre.append("«%s» entrega %s y el padron tiene %d sin municipio"
                                 % (etq, n_entregado, _sin_mun))
        if mezcla:
            R.add(CRITICO, "Funcional",
                  "El selector de municipio mezcla plazas homonimas",
                  " | ".join(mezcla[:3]) + ". Un municipio se identifica por "
                  "(estado, municipio): es el error 30a.", 30)
        if descuadre:
            R.add(CRITICO, "Funcional",
                  "Un control geografico promete un numero y entrega otro",
                  " | ".join(descuadre[:3]) + ". Es el error 30b: la etiqueta "
                  "cuenta registros.", 30)
        if not mezcla and not descuadre:
            R.add(BIEN, "Funcional",
                  "Los %d controles geograficos sondeados entregan el parque que "
                  "prometen, y cada plaza una sola entidad" % len(geo),
                  "; ".join((g.get("etiqueta") or "")[:40] for g in geo[:5]))

    # ------------------------------------------------------------------
    #  ERROR 28 · la fila vigente de una estacion es la del corte mas reciente.
    # ------------------------------------------------------------------
    pa, pc = dat.get("vec_precio_todos"), dat.get("vec_precio_corte")
    if pa is not None and pc is not None:
        if abs(pa - pc) > 0.0001:
            R.add(CRITICO, "Funcional",
                  "El radio muestra un precio propio distinto segun el selector "
                  "de periodo: $%.2f contra $%.2f" % (pa, pc),
                  "Con «Todos los periodos» la estacion se lee del corte mas "
                  "viejo de la ventana mientras sus competidores vienen del mas "
                  "reciente. Es el error 28.", 28)
        else:
            R.add(BIEN, "Funcional",
                  "El radio muestra el mismo precio propio ($%.2f) con un corte "
                  "y con todos los periodos" % pc,
                  "Medido sobre una estacion que SI cambio de precio en la "
                  "ventana, elegida en Python.")

    # ------------------------------------------------------------------
    #  P4 · el piso de estaciones de los extremos de la comparativa.
    #
    #  Se mide contra lo que el grafico pinto y el piso se toma del
    #  SUBTITULO, que es la promesa que el usuario lee. Si el subtitulo
    #  declara un piso, ninguna barra puede tener menos estaciones que el.
    # ------------------------------------------------------------------
    sub = cmpd.get("sub") or ""
    m = re.search(r"con al menos (\d+) estaciones", sub)
    if m and etqs:
        piso = int(m.group(1))
        ns = []
        for e in (cmpd.get("ejes") or []):
            mm = re.search(r"·\s*([\d,]+)\s*$", e)
            if mm:
                ns.append(int(mm.group(1).replace(",", "")))
        if len(ns) != len(etqs):
            # No se pudo leer un n por barra: callarse es mejor que gritar lobo.
            pass
        else:
            bajos = [x for x in ns if x < piso]
            if bajos:
                R.add(CRITICO, "Funcional",
                      "La comparativa declara un piso de %d estaciones y pinta "
                      "%d barra(s) por debajo" % (piso, len(bajos)),
                      "Valores: %s. El rótulo describe algo que el código no "
                      "cumple (regla 1.6)." % sorted(bajos)[:5])
            else:
                R.add(BIEN, "Funcional",
                      "El piso de la comparativa se cumple: %d barras, mínimo "
                      "%d estaciones, piso declarado %d"
                      % (len(ns), min(ns), piso))
    elif etqs and "no se aplicó el piso" not in sub and "entre los" not in sub \
            and "entre las" not in sub and len(etqs) >= 14:
        R.add(ALERTA, "Funcional",
              "La comparativa recorta a 14 barras sin declarar el piso",
              "El subtítulo dice «%s». P4: un piso silencioso es tan malo como "
              "el ruido que quita." % sub[:120])

    # ---- ARRANQUE. Los dos relojes, publicados para ver la deriva ----
    if dat.get("arranque"):
        R.add(BIEN, "Funcional",
              "El tablero entrega el DOM en %d ms y el selector ofrece %d corte(s)"
              % (dat["arranque"], dat.get("cortes_selector") or 0),
              "Arranque en dos tiempos: se pinta con el último corte y los "
              "anteriores se parsean después. Cifra para comparar semana con semana.")
    if dat.get("cortes_selector") is not None and dat.get("cortes_selector") < 3:
        R.add(ALERTA, "Funcional",
              "El selector de periodo quedó con %d opción(es)" % dat["cortes_selector"],
              "El segundo tiempo del arranque no terminó de cargar los cortes "
              "anteriores, o el padrón trae uno solo.")

    # ---- MAPA DE CENTAVOS. La suma de los peldaños es el conteo ----
    cen = dat.get("centavos")
    if not cen:
        R.add(AVISO, "Funcional", "No se pudo leer el mapa de centavos del radio",
              "El panel no abrió o la estación elegida no tiene competidores.")
    elif cen.get("marcados") != 1:
        R.add(CRITICO, "Funcional",
              "El mapa de centavos marca %d peldaños como propios" % cen.get("marcados"),
              "Tiene que haber exactamente uno: el del precio de la estación de "
              "referencia. Sin él, el dueño no sabe dónde está parado.")
    elif cen.get("suma") != cen.get("competidores"):
        R.add(CRITICO, "Funcional",
              "El mapa de centavos suma %s donde el panel declara %s competidores"
              % (cen.get("suma"), cen.get("competidores")),
              "Los peldaños cuentan ESTACIONES del radio: si no cuadran con el "
              "conteo del propio panel, uno de los dos miente. Es el error de "
              "conteo que este proyecto ya cometió seis veces.", 21)
    else:
        R.add(BIEN, "Funcional",
              "El mapa de centavos cuadra: %d peldaños suman los %d competidores del radio"
              % (cen.get("peldanos"), cen.get("competidores")),
              "Y marca exactamente un peldaño como propio.")

    # ---- HOJA DE IMPRESION. Aislamiento y pie obligatorio ----
    hj = dat.get("hoja")
    if not hj:
        R.add(AVISO, "Funcional", "No se pudo sondear la hoja de impresión", "")
    else:
        vis = [x for x in (hj.get("visibles") or [])]
        sobra = [x for x in vis if x not in ("vecPanel",)]
        pie = hj.get("pie") or ""
        fallas = []
        if sobra:
            fallas.append("arrastra %s" % ", ".join(sobra[:4]))
        if hj.get("topbar") != "none":
            fallas.append("imprime la barra superior")
        if not dat.get("hoja_boton"):
            fallas.append("el bot\u00f3n no llam\u00f3 a window.print()")
        if "No estima m\u00e1rgenes de terceros" not in pie:
            fallas.append("le falta el pie obligatorio")
        for mala in ("litros", "volumen de venta", "utilidad proyectada", "podr\u00eda ahorrar"):
            if mala in pie.lower():
                fallas.append("el pie dice \u00ab%s\u00bb" % mala)
        if fallas:
            R.add(CRITICO, "Funcional",
                  "La hoja de impresión no sale limpia: %s" % "; ".join(fallas),
                  "Lo que se imprime sale de la oficina en papel y ahí ya no se "
                  "puede corregir. Dos puntos de entrada y sólo dos, con su pie.")
        else:
            R.add(BIEN, "Funcional",
                  "La hoja de impresión deja sólo el panel elegido y lleva su pie",
                  (hj.get("enc") or "").replace("\n", " \u00b7 ")[:150])

    # ---- ERROR 23. Coordenadas compartidas, censadas en el mapa ----
    cps = dat.get("compartidas")
    if cps is None:
        R.add(AVISO, "Funcional", "No se censaron las coordenadas compartidas",
              "Python no encontró ninguna, o no se pudo capturar el mapa.", 23)
    elif not cps:
        R.add(BIEN, "Funcional",
              "Ninguna coordenada del corte la comparten dos estaciones",
              "Nada que censar esta semana · error 23")
    else:
        malas = [c for c in cps if c["marcas"] != 1 or c["permisos"] < c["esperados"]]
        if malas:
            c = malas[0]
            R.add(CRITICO, "Funcional",
                  "Una coordenada compartida esconde estaciones (%s, %s)" % (c["la"], c["lo"]),
                  "Se dibujaron %d marcador(es) y el globo nombra %d de las %d "
                  "estaciones que hay en ese punto. La de abajo es inalcanzable a "
                  "cualquier zoom." % (c["marcas"], c["permisos"], c["esperados"]), 23)
        else:
            R.add(BIEN, "Funcional",
                  "Las %d coordenadas compartidas del corte llevan un marcador que "
                  "nombra a todas sus estaciones" % len(cps),
                  " · ".join("%s,%s: %d estaciones en 1 marcador"
                             % (c["la"], c["lo"], c["permisos"]) for c in cps))

    # ---- ERROR 31. Los rotulos del simulador con el costo VACIO ----
    rot = dat.get("sim_rotulos")
    if rot is None:
        R.add(AVISO, "Funcional", "No se pudieron leer los rótulos del simulador",
              "El panel no abrió o no hay estaciones en el selector.", 31)
    elif not rot:
        R.add(AVISO, "Funcional", "El simulador no pintó ninguna tarjeta", "", 31)
    else:
        malos = [x for x in rot if "margen" in x.lower()]
        if malos:
            R.add(CRITICO, "Funcional",
                  "El simulador imprime «margen» sin costo por litro capturado",
                  "Tarjeta(s): %s. Sin costo no hay margen, hay diferencial "
                  "(regla 1.4). Un rótulo es una afirmación sobre el producto."
                  % ", ".join(malos[:3]), 31)
        else:
            R.add(BIEN, "Funcional",
                  "Las %d tarjetas del simulador no llaman «margen» a un "
                  "diferencial con el costo vacío" % len(rot),
                  " · ".join(rot))

    # ---- ERROR 32. La oracion del patron semanal ----
    fr = dat.get("patron_frase")
    if not fr:
        R.add(AVISO, "Funcional", "El patrón semanal no pintó su nota", "", 32)
    else:
        bajo = fr.lower()
        if "en nacional" in bajo:
            R.add(CRITICO, "Funcional",
                  "El patrón semanal dice «en nacional» dentro de una oración",
                  "Imprimió: «%s». Un valor que se imprime en varios sitios "
                  "tiene que servir en TODOS los papeles en que se imprime."
                  % fr[:150], 32)
        else:
            R.add(BIEN, "Funcional",
                  "La oración del patrón semanal nombra bien su ámbito",
                  fr[:140])

    # ---- ERROR 33. El briefing con una estacion sin vecinos en el radio ----
    bl = dat.get("brief_lineas")
    bp = dat.get("brief_permiso") or ""
    if bl is None:
        R.add(AVISO, "Funcional",
              "No se pudo sondear el briefing con alcance degradado",
              "No se eligió estación sin vecinos, o la página no cargó.", 33)
    elif not bl:
        R.add(AVISO, "Funcional",
              "El briefing no pintó líneas para %s" % bp, "", 33)
    else:
        texto = " ".join(bl)
        bajo = texto.lower()
        fallas = []
        if "tu radio" in bajo:
            fallas.append("dice «tu radio»")
        if "top 3" in bajo:
            fallas.append("recomienda un ajuste para «entrar al top 3»")
        if fallas:
            R.add(CRITICO, "Funcional",
                  "El briefing trata como radio un universo degradado (%s)" % bp,
                  "%s, y esa estación no tiene un solo vecino dentro del radio: "
                  "el universo es su municipio o su estado. Imprimió: «%s»"
                  % (" y ".join(fallas), texto[:200]), 33)
        else:
            R.add(BIEN, "Funcional",
                  "El briefing declara el alcance real cuando el radio no alcanza",
                  "Estación sin vecinos elegida en Python (%s): %s"
                  % (bp, texto[:160]))



# ─────────────────────────────────────────────────────────────────────
#  SUBCUENTAS — que el recorte sea FISICO, como dice la promesa
#
#  Hallazgo del 2 de noviembre de 2026 (error 19). preparar_subcuentas.py
#  recortaba solo fallback.csv y catalogo_estaciones.csv. conducta.csv y
#  denue.csv viajaban COMPLETOS, nacionales, dentro de cada carpeta de
#  subcuenta. En pantalla no se notaba —los dos se usan como indice
#  cruzado contra el padron local— pero cualquiera con la URL de una
#  subcuenta podia descargar el comportamiento de precio de las 13,853
#  estaciones del pais y el DENUE con domicilio y personal ocupado.
#
#  El docstring del generador promete que "el recorte es fisico, no
#  cosmetico" y que la subcuenta "no ve la cartera de la comercializadora
#  y no ve a los demas clientes". Eso es una afirmacion sobre el producto
#  y la regla 1.6 obliga a que sea verificable contra el archivo. No lo
#  era. Este bloque la verifica midiendo distancias, no leyendo codigo.
# ─────────────────────────────────────────────────────────────────────
def _hav(la1, lo1, la2, lo2):
    import math
    rt = 6371.0
    p = math.radians
    x = (math.sin(p(la2 - la1) / 2) ** 2 +
         math.cos(p(la1)) * math.cos(p(la2)) * math.sin(p(lo2 - lo1) / 2) ** 2)
    return 2 * rt * math.asin(math.sqrt(x))


def _precio(v):
    """Replica toNumber del tablero: fuera de [15, 45] no es precio."""
    try:
        x = float(str(v).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    return x if 15.0 <= x <= 45.0 else None


_SIN_DATO = ("no especificado", "sin dato", "sin datos", "n/d", "nd", "na",
             "n/a", "-", "\u2014", "null", "undefined")


def _txt(v):
    t = str(v or "").strip()
    return "" if t.lower() in _SIN_DATO else t


def _cuantil(v, q):
    pos = (len(v) - 1) * q
    base = int(pos)
    resto = pos - base
    if base + 1 < len(v):
        return v[base] + resto * (v[base + 1] - v[base])
    return v[base]


def _padron_vigente(raiz):
    """Una fila por estacion del corte mas reciente, con coordenada del catalogo."""
    fb = filas(os.path.join(raiz, "fallback.csv")) or []
    cat = filas(os.path.join(raiz, "catalogo_estaciones.csv")) or []
    coord = {}
    for r in cat:
        k = _norm_permiso(r.get("Permiso CRE") or r.get("Permiso"))
        try:
            la = float(r.get("Lat") or "")
            lo = float(r.get("Lon") or "")
        except (TypeError, ValueError):
            continue
        if la == 0 or lo == 0:
            continue
        if not (14.0 <= la <= 33.0 and -118.5 <= lo <= -86.0):
            continue
        coord[k] = (la, lo)
    if not fb:
        return [], ""
    ult = max((r.get("Fecha") or "") for r in fb)
    out = []
    for r in fb:
        if (r.get("Fecha") or "") != ult:
            continue
        k = _norm_permiso(r.get("Permiso CRE"))
        la, lo = coord.get(k, (None, None))
        out.append({"permiso": (r.get("Permiso CRE") or "").strip(), "k": k,
                    "estado": _txt(r.get("Estado")), "municipio": _txt(r.get("Municipio")),
                    "regular": _precio(r.get("Regular")), "lat": la, "lon": lo})
    return out, ult


def _radio_km(raiz):
    t = leer(os.path.join(raiz, "index.html")) or ""
    m = re.search(r"RADIO_KM:\s*([\d.]+)", t)
    try:
        return float(m.group(1)) if m else 5.0
    except ValueError:
        return 5.0


def _muestra_bandas(raiz, cuantas=10, muestra=2200):
    """ERROR 29. Devuelve estaciones cuya insignia PUEDE salir mal si la cache
    de bandas no identifica el universo: las que comparten numero de vecinos
    con otra estacion de clase distinta. Elegir un caso que no pueda fallar es
    el error 20 —una comprobacion que no comprueba reporta en verde—."""
    import math
    base, _ = _padron_vigente(raiz)
    con = [r for r in base if r["regular"] is not None and r["lat"] is not None]
    if len(con) < 200:
        return []
    radio = _radio_km(raiz)
    if not radio:
        return []
    paso = radio / 110.574
    celdas = {}
    for r in con:
        celdas.setdefault((int(math.floor(r["lat"] / paso)),
                           int(math.floor(r["lon"] / paso))), []).append(r)
    paso_m = max(1, len(con) // muestra)
    clases, porN = {}, {}
    for idx in range(0, len(con), paso_m):
        r = con[idx]
        ci = int(math.floor(r["lat"] / paso))
        cj = int(math.floor(r["lon"] / paso))
        kmc = paso * 111.320 * math.cos(math.radians(r["lat"]))
        dj = max(1, int(math.ceil(radio / kmc))) if kmc > 0.001 else 1
        vec = []
        for i in range(ci - 1, ci + 2):
            for j in range(cj - dj, cj + dj + 1):
                for x in celdas.get((i, j), ()):
                    if _hav(r["lat"], r["lon"], x["lat"], x["lon"]) <= radio:
                        vec.append(x["regular"])
        if len(vec) < 8:
            continue
        vec.sort()
        p25, p75, p90 = (_cuantil(vec, .25), _cuantil(vec, .75), _cuantil(vec, .90))
        v = r["regular"]
        cl = "justo" if v <= p25 else "riesgo" if v >= p90 else "alto" if v >= p75 else "banda"
        clases[r["permiso"]] = cl
        porN.setdefault(len(vec), []).append((r["permiso"], cl))
    elegidas = []
    for n in sorted(porN):
        grupo = porN[n]
        distintas = sorted({c for _, c in grupo})
        if len(distintas) < 2:
            continue
        for cl in distintas:
            for perm, c in grupo:
                if c == cl:
                    elegidas.append((perm, c))
                    break
        if len(elegidas) >= cuantas:
            break
    return elegidas[:cuantas]


def _estacion_sin_vecinos(raiz, radio=5.0):
    """Permiso de una estacion con CERO vecinos dentro del radio y fuera del
    top 3 de su universo degradado · error 33.

    Replica la rejilla corregida por latitud y la Haversine de index.html. Se
    elige en Python porque la sonda no puede saber que estacion no tiene
    vecinos, y porque un caso que NO pueda fallar reporta en verde.
    """
    import math
    fb = filas(os.path.join(raiz, "fallback.csv")) or []
    cat = filas(os.path.join(raiz, "catalogo_estaciones.csv")) or []
    coord = {}
    for c in cat:
        try:
            coord[(c.get("Permiso CRE") or "").strip()] = (float(c["Lat"]), float(c["Lon"]))
        except (TypeError, ValueError, KeyError):
            pass
    ult = {}
    for r in fb:
        k = (r.get("Permiso CRE") or "").strip()
        if not k:
            continue
        if k not in ult or r["Fecha"] > ult[k]["Fecha"]:
            ult[k] = r

    def precio(r):
        try:
            v = float(r.get("Regular"))
        except (TypeError, ValueError):
            return None
        return v if v >= 15.0 else None

    pts = []
    for k, r in ult.items():
        v = precio(r)
        if v is None:
            continue
        pts.append((k, v, r.get("Estado") or "", r.get("Municipio") or "", coord.get(k)))
    if not pts:
        return None
    paso = radio / 111.320
    cel = {}
    for p in pts:
        c = p[4]
        if not c or not (14.0 <= c[0] <= 33.0 and -118.5 <= c[1] <= -86.0):
            continue
        cel.setdefault((int(math.floor(c[0] / paso)), int(math.floor(c[1] / paso))), []).append(p)

    def km(a, b):
        g = math.pi / 180
        dla = (b[0] - a[0]) * g
        dlo = (b[1] - a[1]) * g
        h = (math.sin(dla / 2) ** 2 +
             math.cos(a[0] * g) * math.cos(b[0] * g) * math.sin(dlo / 2) ** 2)
        return 2 * 6371.0 * math.asin(min(1.0, math.sqrt(h)))

    por_mun, por_edo = {}, {}
    for p in pts:
        por_mun.setdefault((p[2], p[3]), []).append(p[1])
        por_edo.setdefault(p[2], []).append(p[1])
    nac = sorted(p[1] for p in pts)

    mejor = None
    for p in pts:
        c = p[4]
        if not c or not (14.0 <= c[0] <= 33.0 and -118.5 <= c[1] <= -86.0):
            continue
        ci = int(math.floor(c[0] / paso))
        cj = int(math.floor(c[1] / paso))
        kmc = paso * 111.320 * math.cos(c[0] * math.pi / 180)
        dj = max(1, int(math.ceil(radio / kmc))) if kmc > 0.001 else 1
        n = 0
        for i in range(ci - 1, ci + 2):
            for j in range(cj - dj, cj + dj + 1):
                for q in cel.get((i, j), ()):
                    if km(c, q[4]) <= radio:
                        n += 1
                        if n >= 2:
                            break
                if n >= 2:
                    break
            if n >= 2:
                break
        if n >= 2:
            continue
        ms = por_mun.get((p[2], p[3]), [])
        uni = ms if len(ms) >= 2 else (por_edo.get(p[2], []) if len(por_edo.get(p[2], [])) >= 2 else nac)
        otros = sorted(uni)
        try:
            otros.remove(p[1])
        except ValueError:
            pass
        if len(otros) < 3:
            continue
        pos = 1 + sum(1 for x in otros if x < p[1] - 0.0001)
        if pos <= 3:
            continue
        holgura = p[1] - otros[2]
        if mejor is None or holgura > mejor[0]:
            mejor = (holgura, p[0])
    return mejor[1] if mejor else None


def _coords_compartidas(raiz):
    """Coordenadas que dos o mas estaciones del corte vigente comparten EXACTO.

    Devuelve [(lat, lon, cuantas)]. La CNE publica dos permisos para un mismo
    sitio y dibujar un circulo sobre otro dejaba a la de abajo inalcanzable a
    cualquier zoom (error 23). No se separan unos metros: eso seria moverla de
    donde la fuente dice que esta.
    """
    base, _ = _padron_vigente(raiz)
    pos = {}
    for r in base:
        if r["lat"] is None or r["lon"] is None:
            continue
        pos.setdefault((r["lat"], r["lon"]), set()).add(r["k"])
    out = [(a, b, len(v)) for (a, b), v in pos.items() if len(v) > 1]
    out.sort(key=lambda x: -x[2])
    return out


def _estacion_con_muchos_vecinos(raiz, minimo=30):
    """Permiso de una estacion con muchos competidores dentro del radio.

    El mapa de centavos suma peldanos; un radio de dos estaciones no prueba
    que la suma cuadre. Se elige una plaza densa para que el conteo PUEDA
    fallar, que es la condicion de una comprobacion que comprueba.
    """
    import math
    base, _ = _padron_vigente(raiz)
    pts = [r for r in base
           if r["lat"] is not None and r["lon"] is not None and r["regular"] is not None]
    if not pts:
        return None
    radio = 5.0
    paso = radio / 111.320
    cel = {}
    for r in pts:
        cel.setdefault((int(math.floor(r["lat"] / paso)), int(math.floor(r["lon"] / paso))), []).append(r)
    mejor = None
    for r in pts:
        ci = int(math.floor(r["lat"] / paso))
        cj = int(math.floor(r["lon"] / paso))
        kmc = paso * 111.320 * math.cos(r["lat"] * math.pi / 180)
        dj = max(1, int(math.ceil(radio / kmc))) if kmc > 0.001 else 1
        n = 0
        for i in range(ci - 1, ci + 2):
            for j in range(cj - dj, cj + dj + 1):
                for q in cel.get((i, j), ()):
                    if _hav(r["lat"], r["lon"], q["lat"], q["lon"]) <= radio:
                        n += 1
        if n >= minimo and (mejor is None or n > mejor[0]):
            mejor = (n, r["permiso"])
        if mejor and mejor[0] > 120:
            break
    return mejor[1] if mejor else None


def _plazas_homonimas(raiz, cuantas=3):
    """ERROR 30. Pares (estado, municipio) cuyo NOMBRE existe en dos o mas
    entidades: son los que el selector mezclaba en una sola opcion."""
    base, _ = _padron_vigente(raiz)
    pares = {}
    for r in base:
        if not r["municipio"]:
            continue
        pares.setdefault((r["estado"], r["municipio"]), set()).add(r["k"])
    porNombre = {}
    for (edo, mun) in pares:
        porNombre.setdefault(mun, []).append(edo)
    salida = []
    for mun in sorted(porNombre):
        if len(porNombre[mun]) < 2:
            continue
        mejor = max(porNombre[mun], key=lambda e: len(pares[(e, mun)]))
        salida.append(((mejor or "?") + "\u00BB" + mun, len(pares[(mejor, mun)])))
    # Las plazas homonimas con mas parque: un caso de tres estaciones prueba
    # menos que uno de 185, y la lista alfabetica no es la mas exigente.
    salida.sort(key=lambda x: -x[1])
    return salida[:cuantas]


def _sin_geo(raiz):
    """Estaciones del corte vigente sin estado y sin municipio."""
    base, _ = _padron_vigente(raiz)
    sin_edo = len({r["k"] for r in base if not r["estado"]})
    sin_mun = len({r["k"] for r in base if not r["municipio"]})
    return sin_edo, sin_mun


def _norm_permiso(s):
    k = "".join(str(s or "").split()).upper()
    return k[4:] if k.startswith("CNE/") else k


def bloque_entrega(raiz, R):
    """El paquete del lunes pasado, ¿llegó a main? · error 18, segunda forma.

    El 21 de diciembre de 2026 la auditoría reportó 0 críticos sobre un sitio
    que llevaba una semana sin los arreglos de los errores 31 y 32: el ZIP del
    14 nunca se subió, y como los centinelas que los vigilan viajaban en ESE
    mismo ZIP, el detector faltaba junto con lo detectado. Una comprobación no
    puede vigilar el paquete que la transporta.

    Lo que sí sobrevive a esa trampa es comparar dos relojes independientes:
    la fecha que declara el LEEME de la última entrega —que sólo cambia cuando
    alguien sube un paquete— contra la fecha del último corte, que la escribe
    el flujo diario. Si el LEEME se queda atrás mientras los cortes avanzan,
    hubo entregas que no llegaron.
    """
    leeme = None
    for n in os.listdir(raiz):
        if n.upper().startswith("LEEME") and n.lower().endswith(".txt"):
            leeme = n
            break
    if not leeme:
        R.add(ALERTA, "Entrega", "No hay LEEME de la última entrega en la raíz",
              "Sin él no se puede saber qué paquete está publicado.", 18)
        return
    t = leer(os.path.join(raiz, leeme)) or ""
    m = re.search(r"(\d{1,2})\s+DE\s+([A-ZÁÉÍÓÚ]+)\s+DE\s+(\d{4})", t.upper())
    MESES = {"ENERO": 1, "FEBRERO": 2, "MARZO": 3, "ABRIL": 4, "MAYO": 5,
             "JUNIO": 6, "JULIO": 7, "AGOSTO": 8, "SEPTIEMBRE": 9,
             "OCTUBRE": 10, "NOVIEMBRE": 11, "DICIEMBRE": 12}
    if not m or m.group(2) not in MESES:
        R.add(AVISO, "Entrega", "El LEEME no declara una fecha legible",
              "Archivo: %s" % leeme, 18)
        return
    import datetime
    try:
        fe = datetime.date(int(m.group(3)), MESES[m.group(2)], int(m.group(1)))
    except ValueError:
        R.add(AVISO, "Entrega", "La fecha del LEEME no es válida", leeme, 18)
        return
    fb = filas(os.path.join(raiz, "fallback.csv")) or []
    if not fb:
        return
    ult = max((r.get("Fecha") or "") for r in fb)
    try:
        fc = datetime.date(*[int(x) for x in ult.split("-")])
    except (ValueError, TypeError):
        return
    dias = (fc - fe).days
    # Diez días: la entrega es semanal y el corte del día aún no existe cuando
    # corre la auditoría, así que 7 u 8 días de distancia son normales.
    if dias > 10:
        R.add(CRITICO, "Entrega",
              "El paquete publicado tiene %d días de atraso contra el padrón" % dias,
              "El LEEME de la raíz declara la entrega del %s y el último corte "
              "es del %s. Es el error 18 en su segunda forma: un ZIP que no se "
              "subió deja fuera también los centinelas que lo vigilaban. "
              "Verifica contra el reporte del lunes pasado qué arreglos faltan."
              % (fe.isoformat(), ult), 18)
    else:
        R.add(BIEN, "Entrega",
              "El paquete publicado está al día: entrega del %s, corte del %s"
              % (fe.isoformat(), ult),
              "%d día(s) de distancia; se alerta arriba de 10." % dias)


def bloque_subcuentas(raiz, R):
    """Error 19: todo CSV por permiso entregado a una subcuenta debe venir recortado."""
    cat = filas(os.path.join(raiz, "catalogo_estaciones.csv"))
    if not cat:
        return
    coord = {}
    for r in cat:
        try:
            la, lo = float(r["Lat"]), float(r["Lon"])
        except (TypeError, ValueError, KeyError):
            continue
        if 14.0 <= la <= 33.0 and -118.5 <= lo <= -86.0:
            coord[_norm_permiso(r.get("Permiso CRE"))] = (la, lo)

    revisadas = fugas = 0
    for dirpath, _dn, fn in os.walk(os.path.join(raiz, "clientes")):
        # El padron vive en la carpeta del CLIENTE y las subcuentas en
        # `clientes/<cliente>/clientes/<slug>/`: hay DOS niveles entre el slug
        # y subcuentas.csv. Buscar solo uno dejo este bloque sin revisar nada,
        # reportando «No hay subcuentas que verificar» con tres activas. Una
        # comprobacion que no comprueba es peor que ninguna: da por verificado
        # lo que nadie midio. Hallado el 9 de noviembre de 2026.
        pad = None
        for arriba in (os.path.dirname(dirpath),
                       os.path.dirname(os.path.dirname(dirpath))):
            cand = os.path.join(arriba, "subcuentas.csv")
            if os.path.exists(cand):
                pad = cand
                break
        if not pad:
            continue
        slug = os.path.basename(dirpath)
        fila = None
        for s in (filas(pad) or []):
            if (s.get("slug") or "").strip() == slug:
                fila = s
                break
        if not fila or (fila.get("activo") or "si").strip().lower() not in ("si", "sí", "s", "1", "true"):
            continue
        tgt = _norm_permiso(fila.get("permiso_cre"))
        if tgt not in coord:
            R.add(ALERTA, "Subcuentas", "%s: su permiso no tiene coordenada" % slug,
                  "No se pudo verificar el recorte.", 19)
            continue
        try:
            radio = float((fila.get("radio_datos_km") or "").strip() or 0) \
                    or max(15.0, float((fila.get("radio_km") or "5").strip()) * 3)
        except ValueError:
            radio = 15.0
        la0, lo0 = coord[tgt]
        revisadas += 1

        # TODO csv del paquete que lleve columna "Permiso CRE" debe venir
        # recortado. Se descubre por extension, no por una lista fija: un
        # archivo nuevo del ETL queda cubierto el dia que aparece.
        for arch in sorted(f for f in os.listdir(dirpath) if f.endswith(".csv")):
            fs = filas(os.path.join(dirpath, arch))
            if not fs or "Permiso CRE" not in fs[0]:
                continue        # historico.csv y reporte_mercado.csv son agregados
            fuera = []
            for r in fs:
                p = _norm_permiso(r.get("Permiso CRE"))
                if p not in coord:
                    continue
                d = _hav(la0, lo0, coord[p][0], coord[p][1])
                if d > radio + 0.5:
                    fuera.append((p, round(d, 1)))
            if fuera:
                fugas += 1
                R.add(CRITICO, "Subcuentas",
                      "%s/%s entrega %d estacion(es) fuera de su radio" % (slug, arch, len(fuera)),
                      "Radio de datos %.0f km. Ejemplos a %s km. El recorte de esta "
                      "subcuenta no es fisico: con la URL se descarga el archivo "
                      "completo. Es el error 19."
                      % (radio, ", ".join(str(x[1]) for x in fuera[:3])), 19)
        if _norm_permiso(tgt) not in {
                _norm_permiso(r.get("Permiso CRE"))
                for r in (filas(os.path.join(dirpath, "fallback.csv")) or [])}:
            R.add(ALERTA, "Subcuentas", "%s no contiene su propia estacion" % slug,
                  "El tablero abrira sin la estacion del cliente.", 19)
    if revisadas and not fugas:
        R.add(BIEN, "Subcuentas",
              "%d subcuenta(s) con recorte fisico verificado por distancia" % revisadas)
    elif not revisadas:
        R.add(AVISO, "Subcuentas", "No hay subcuentas que verificar")


# ──────────────────────────────────────────────────────────────────
#  INSTANCIAS — que el recorte del CLIENTE también sea físico
#
#  Hallazgo del 9 de noviembre de 2026 (error 20). `preparar_cliente.py`
#  recortaba por la columna `Estado`, y `filtrar_csv` copiaba el archivo
#  nacional COMPLETO cuando esa columna no existía. `conducta.csv` y
#  `denue.csv` no la tienen: viajaban enteros dentro de la carpeta del
#  cliente —comportamiento de precio de todo el padrón y el DENUE con
#  domicilio, CP y personal ocupado— mientras el resumen del generador los
#  listaba como «recortado».
#
#  Es el error 19 un nivel más arriba, y la lección es la misma: donde hay
#  una promesa sobre los datos entregados, la comprobación mide los datos
#  entregados. El alcance del cliente no se lee de una constante ni de
#  APP_CONFIG —que no lo guarda—: se deduce de SU propio catálogo, que es
#  el archivo que define qué estaciones le pertenecen.
#
#  Contra los falsos positivos: solo cuenta como fuga un permiso que el
#  catálogo NACIONAL sí conoce y el del cliente no. Los permisos que no
#  resuelven en ningún catálogo —los `PLACE/…`— son otro asunto, ya
#  cubierto por el bloque de coherencia, y no se cuentan aquí.
# ──────────────────────────────────────────────────────────────────
def bloque_instancias(raiz, R):
    nac = filas(os.path.join(raiz, "catalogo_estaciones.csv"))
    if not nac:
        return
    conocidos = {_norm_permiso(r.get("Permiso CRE")) for r in nac}
    base = os.path.join(raiz, "clientes")
    if not os.path.isdir(base):
        R.add(AVISO, "Instancias", "No hay carpeta clientes/")
        return
    revisadas = fugas = 0
    for dirpath, _dn, fn in os.walk(base):
        if "catalogo_estaciones.csv" not in fn:
            continue
        rel = os.path.relpath(dirpath, raiz)
        cat = filas(os.path.join(dirpath, "catalogo_estaciones.csv"))
        if not cat:
            continue
        universo = {_norm_permiso(r.get("Permiso CRE")) for r in cat}
        if len(universo) >= len(conocidos):
            R.add(AVISO, "Instancias",
                  "%s trae el catálogo nacional completo" % rel,
                  "Instancia de alcance nacional: no hay recorte que verificar.")
            continue
        revisadas += 1
        for arch in sorted(f for f in fn if f.endswith(".csv")):
            if arch == "catalogo_estaciones.csv":
                continue
            fs = filas(os.path.join(dirpath, arch))
            if not fs or "Permiso CRE" not in fs[0]:
                continue       # histórico y reporte de mercado son agregados
            fuera = {p for p in (_norm_permiso(r.get("Permiso CRE")) for r in fs)
                     if p in conocidos and p not in universo}
            if fuera:
                fugas += 1
                R.add(CRITICO, "Instancias",
                      "%s/%s entrega %d estación(es) fuera del alcance del cliente"
                      % (rel, arch, len(fuera)),
                      "Su catálogo tiene %d estaciones y este archivo trae %d que no "
                      "están en él. El recorte de la instancia no es físico: con la "
                      "URL se descarga el archivo nacional entero. Es el error 20."
                      % (len(universo), len(fuera)), 20)
    if revisadas and not fugas:
        R.add(BIEN, "Instancias",
              "%d instancia(s) con recorte físico verificado contra su propio catálogo"
              % revisadas)
    elif not revisadas:
        R.add(AVISO, "Instancias", "No hay instancias recortadas que verificar")


def imprimir(R, markdown=False):
    orden = [CRITICO, ALERTA, AVISO, BIEN]
    etiqueta = {CRITICO: "CRÍTICO", ALERTA: "ALERTA", AVISO: "AVISO", BIEN: "OK"}
    sal = []
    nc, na = len(R.por_sev(CRITICO)), len(R.por_sev(ALERTA))
    if markdown:
        sal.append("# Auditoría del tablero · %s" % HOY.isoformat())
        sal.append("")
        if nc:
            sal.append("## %d hallazgo(s) CRÍTICO(s) — no publiques publicidad hasta resolverlos" % nc)
        elif na:
            sal.append("## Sin críticos · %d alerta(s) para esta semana" % na)
        else:
            sal.append("## Todo en orden")
        sal.append("")
    else:
        sal.append("=" * 72)
        sal.append("AUDITORÍA LB GAS 23 · %s" % HOY.isoformat())
        sal.append("=" * 72)
    for sev in orden:
        items = R.por_sev(sev)
        if not items:
            continue
        if markdown:
            sal.append("### %s (%d)" % (etiqueta[sev], len(items)))
            for i in items:
                ref = " · error %d" % i["err"] if i["err"] else ""
                sal.append("- **%s** — %s%s" % (i["bloque"], i["titulo"], ref))
                if i["detalle"]:
                    sal.append("  %s" % i["detalle"])
            sal.append("")
        else:
            for i in items:
                ref = " [error %d]" % i["err"] if i["err"] else ""
                sal.append("%-8s %-13s %s%s" % (etiqueta[sev], i["bloque"], i["titulo"], ref))
                if i["detalle"] and sev in (CRITICO, ALERTA):
                    for ln in re.findall(r".{1,66}(?:\s|$)", i["detalle"]):
                        if ln.strip():
                            sal.append("                       %s" % ln.strip())
    if not markdown:
        sal.append("-" * 72)
        sal.append("%d crítico(s) · %d alerta(s) · %d aviso(s) · %d verificación(es) en orden"
                   % (nc, na, len(R.por_sev(AVISO)), len(R.por_sev(BIEN))))
    return "\n".join(sal)


# -----------------------------------------------------------------
#  CAMINOS — que CADA llamada a un panel que cuenta estaciones reciba
#  estaciones, no registros.
#
#  Error 24 (16 de noviembre de 2026). Los centinelas de arriba prueban
#  que una linea existe; el error 21 ya habia ensenado que eso no prueba
#  que cubra todos los caminos. Esta semana el mismo fallo aparecio en
#  dos paneles mas: renderRail por el repintado de `resize` y
#  candidatasDe por los dos selectores de estacion. Ninguna cadena fija
#  lo habria visto.
#
#  Este bloque no busca una linea: recorre TODAS las llamadas a los
#  paneles que cuentan estaciones y exige que el argumento venga
#  colapsado —o que la funcion llamada colapse en su primera linea—.
#  Un panel nuevo queda cubierto el dia que se escribe.
# -----------------------------------------------------------------
PANELES_POR_ESTACION = [
    "renderRail", "renderKpis", "renderExtremes", "renderTable",
    "renderConducta", "renderCumplimientoTope", "renderCompetencia",
    "renderCompare", "renderHist", "pintarMapa", "candidatasDe",
    "construirRejilla",
    # Error 35 (28 de diciembre de 2026). renderProfeco queda fuera a proposito
    # -renderDinamica mide el movimiento ENTRE cortes-, y por eso sus DOS
    # pestanas de foto viajaban sin vigilancia: "Por region" rotulaba
    # ESTACIONES sobre 96,379 registros. Se vigilan las pestanas, no el
    # contenedor.
    "renderRegiones", "renderMarcasChart",
    # Error 26 (24 de noviembre de 2026). La lista nombraba PANELES, y tableRows
    # no es un panel: es la funcion que filtra y que sus dos llamadores
    # comparten. Por eso el bloque no vio tableRows(scoped()) el dia que se
    # escribio. Se vigila la funcion que CONSUME, no la que pinta.
    "tableRows",
    # Error 27 (30 de noviembre de 2026). Mismo escalon: universoLocal es la
    # intermedia de bandaLocal, renderBriefing, renderMisEstaciones y
    # calcularSimulacion, y derivaba su universo de periodRows() crudo.
    "universoLocal",
]

#  renderProfeco y renderDinamica reciben los varios cortes A PROPOSITO:
#  miden el movimiento ENTRE cortes (error 18). No se listan arriba.
CRUDAS = ("scoped()", "periodRows()", "state.rows")


def _colapsa_adentro(cuerpo):
    """La funcion sanea su propia entrada en sus primeras lineas de CODIGO.

    Se miran los primeros 400 caracteres del cuerpo ya sin comentarios: un
    comentario largo que explica el arreglo no debe decidir si el arreglo
    existe, y tampoco debe esconderlo.
    """
    return "unicas(" in sin_comentarios(cuerpo)[:400]


def bloque_cache(raiz, R):
    """Que la VERSION del service worker no mienta sobre el contenido.

    Subir VERSION compra el AVISO de actualizacion, no la entrega: el patron es
    stale-while-revalidate. Las dos severidades estan deliberadas:

      · versiones DISTINTAS entre la raiz y clientes/ -> ALERTA. Es el estado
        esperado entre subir el ZIP y la primera corrida del flujo, porque
        clientes/ no viaja en el paquete. Marcarlo critico haria fallar la
        auditoria por hacer bien el despliegue, y una auditoria que grita lobo
        se deja de leer.
      · misma VERSION con contenido DISTINTO -> CRITICO. Las cachees nunca se
        invalidan y el cliente corre codigo viejo sin un solo aviso. Es el
        mecanismo del error 18 trasladado al service worker.
    """
    import hashlib
    rutas = []
    raiz_sw = os.path.join(raiz, "sw.js")
    if os.path.exists(raiz_sw):
        rutas.append(("sw.js", raiz_sw))
    base = os.path.join(raiz, "clientes")
    if os.path.isdir(base):
        for dp, _dn, fn in os.walk(base):
            if "sw.js" in fn:
                rutas.append((os.path.relpath(os.path.join(dp, "sw.js"), raiz),
                              os.path.join(dp, "sw.js")))
    if not rutas:
        R.add(ALERTA, "Cache", "No hay sw.js en el arbol",
              "La PWA deja de funcionar sin red y se pierde la precarga.", 11)
        return
    porVersion = collections.defaultdict(set)
    vistos = []
    for rel, ruta in rutas:
        txt = leer(ruta) or ""
        m = re.search(r'VERSION\s*=\s*["\']([^"\']+)', txt)
        ver = m.group(1) if m else "(sin VERSION)"
        h = hashlib.sha256(txt.encode("utf-8", "replace")).hexdigest()[:12]
        vistos.append((rel, ver, h))
        porVersion[ver].add(h)
    choque = {v: hs for v, hs in porVersion.items() if len(hs) > 1}
    for v, hs in choque.items():
        R.add(CRITICO, "Cache",
              "Dos sw.js distintos comparten la VERSION %s" % v,
              "Hashes: %s. La cache nunca se invalida y el cliente corre codigo "
              "viejo sin aviso. Sube VERSION en el archivo que cambio."
              % ", ".join(sorted(hs)), 18)
    if len(porVersion) > 1 and not choque:
        R.add(ALERTA, "Cache",
              "El arbol tiene %d versiones de sw.js" % len(porVersion),
              "; ".join("%s = %s" % (r_, v) for r_, v, _ in vistos) +
              ". Es la ventana esperada entre subir el ZIP y la primera corrida "
              "del flujo, que regenera clientes/. Si sigue mixta al dia "
              "siguiente, el paso de regenerar instancias esta fallando.")
    elif not choque:
        R.add(BIEN, "Cache",
              "Los %d sw.js del arbol estan en %s y son identicos"
              % (len(vistos), vistos[0][1]))


#  CANDADO DE DATOS FISCALES — por FORMA, nunca por valor
#
#  bloque_publicado revisa una LISTA FIJA de nombres: un generador comercial
#  nuevo en la raiz no lo detectaria, porque es un .py y no esta en la lista.
#  Es la "lista fija que hay que recordar ampliar" de los errores 19 y 20.
#  Esta comprobacion recorre TODO lo publicable y busca la FORMA de una CLABE,
#  de un RFC de persona fisica y de una cuenta NN-NNNNNNNN-N. Guardar el hash
#  del valor real seria peor: los dos espacios se revientan por fuerza bruta.
#  GitHub Pages sirve la raiz entera y el historial de git es permanente.
_FISC_EXT = (".html", ".htm", ".js", ".json", ".csv", ".py", ".txt", ".md",
             ".yml", ".yaml", ".webmanifest", ".xml", ".svg")
_FISC_RX = (
    ("CLABE", re.compile(r"(?<!\d)\d{18}(?!\d)")),
    ("RFC de persona fisica", re.compile(
        r"(?<![A-Za-z0-9])[A-Z\u00D1&]{4}\d{2}(?:0[1-9]|1[0-2])"
        r"(?:0[1-9]|[12]\d|3[01])[A-Z0-9]{3}(?![A-Za-z0-9])")),
    ("cuenta bancaria", re.compile(r"(?<!\d)\d{2}-\d{8}-\d(?!\d)")),
)


def bloque_fiscal(raiz, R):
    hall, revisados = [], 0
    for base, dirs, files in os.walk(raiz):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
        for f in sorted(files):
            if not f.lower().endswith(_FISC_EXT):
                continue
            ruta = os.path.join(base, f)
            try:
                t = io.open(ruta, encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            revisados += 1
            rel = os.path.relpath(ruta, raiz)
            for etq, rx in _FISC_RX:
                m = rx.search(t)
                if m:
                    hall.append("%s: %s con la forma de un(a) %s"
                                % (rel, m.group(0)[:6] + "\u2026", etq))
    if hall:
        R.add(CRITICO, "Fiscal",
              "%d archivo(s) publicable(s) con forma de dato bancario o fiscal"
              % len(hall),
              " | ".join(hall[:4]) + ". El historial de git es permanente: "
              "subir y borrar no revierte nada.")
    else:
        R.add(BIEN, "Fiscal",
              "Ningun archivo publicable trae la forma de una CLABE, un RFC de "
              "persona fisica ni una cuenta bancaria",
              "%d archivo(s) revisado(s) por forma, no por valor." % revisados)


def _envolvente(html, pos):
    """(nombre, [parametros]) de la funcion que contiene la posicion dada.

    Se busca hacia atras la declaracion mas cercana y se confirma que la
    posicion cae dentro de sus llaves: una declaracion anterior que ya cerro
    no envuelve nada.
    """
    mejor = None
    for m in re.finditer(r"function\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)", html):
        if m.start() > pos:
            break
        mejor = m
    if not mejor:
        return None
    j = html.find("{", mejor.end() - 1)
    if j < 0 or j > pos:
        return None
    d, k = 0, j
    while k < len(html):
        if html[k] == "{":
            d += 1
        elif html[k] == "}":
            d -= 1
            if d == 0:
                break
        k += 1
    if pos > k:
        return None
    pars = [x.strip() for x in mejor.group(2).split(",") if x.strip()]
    return (mejor.group(1), pars)


def bloque_caminos(raiz, R):
    ruta = os.path.join(raiz, "index.html")
    if not os.path.exists(ruta):
        return
    html = sin_comentarios(io.open(ruta, encoding="utf-8").read())

    def cuerpo(nombre):
        i = html.find("function " + nombre)
        if i < 0:
            return ""
        j = html.find("{", i)
        d = 0
        k = j
        while k < len(html):
            if html[k] == "{":
                d += 1
            elif html[k] == "}":
                d -= 1
                if d == 0:
                    break
            k += 1
        return html[i:k + 1]

    malos, revisados, protegidos = [], 0, []
    for fn in PANELES_POR_ESTACION:
        cpo = cuerpo(fn)
        if not cpo:
            R.add(ALERTA, "Caminos", "No existe la función %s" % fn,
                  "La lista de paneles quedó desfasada del código: averígualo "
                  "antes de dar el bloque por bueno.", 24)
            continue
        seguro = _colapsa_adentro(cpo)
        if seguro:
            protegidos.append(fn)
        for m in re.finditer(r"(?<![A-Za-z0-9_])" + fn + r"\s*\(([^;{}]{0,60})", html):
            if html[max(0, m.start() - 30):m.start()].rstrip().endswith("function"):
                continue
            revisados += 1
            arg = m.group(1).strip()
            if seguro:
                continue
            visto = False
            for cruda in CRUDAS:
                if arg.startswith(cruda[:-1]) or arg == cruda or arg.startswith(cruda):
                    malos.append("%s(%s)" % (fn, arg[:28]))
                    visto = True
                    break
            if visto:
                continue
            # ERROR 35 (28 de diciembre de 2026). El bloque seguia UN salto: veia
            # el argumento literal. renderProfeco(scoped()) reenviaba sus propios
            # cortes a renderRegiones(rows) -un identificador pelado-, y el
            # bloque daba verde mientras la pestana contaba 96,379 registros
            # bajo el rotulo ESTACIONES. Se sigue UN salto mas, y solo uno:
            # si el argumento es un PARAMETRO de la funcion que envuelve la
            # llamada, y esa funcion recibe de alguien un conjunto crudo, el
            # panel esta recibiendo registros por intermediario.
            # El capturado trae lo que sigue al parentesis: "rows)" o "rows, x".
            ident = arg.split(")")[0].split(",")[0].strip()
            if not re.match(r"^[A-Za-z_$][\w$]*$", ident):
                continue
            env = _envolvente(html, m.start())
            if not env or ident not in env[1]:
                continue
            for m2 in re.finditer(r"(?<![A-Za-z0-9_])" + env[0] + r"\s*\(([^;{}]{0,60})", html):
                if html[max(0, m2.start() - 30):m2.start()].rstrip().endswith("function"):
                    continue
                a2 = m2.group(1).strip()
                if any(a2.startswith(c[:-1]) or a2 == c or a2.startswith(c) for c in CRUDAS):
                    malos.append("%s(%s) <- %s(%s)" % (fn, ident, env[0], a2[:18]))
                    break

    if malos:
        R.add(CRITICO, "Caminos",
              "%d llamada(s) pasan registros a un panel que cuenta estaciones"
              % len(malos),
              ", ".join(sorted(set(malos))) +
              ". El panel contará renglones y los rotulará estaciones: es el "
              "factor 7 de los errores 15, 18, 21, 22 y 24. El saneamiento va "
              "DENTRO de la función que consume.", 24)
    else:
        R.add(BIEN, "Caminos",
              "%d llamada(s) a %d panel(es) por estación, ninguna con registros crudos"
              % (revisados, len(PANELES_POR_ESTACION)),
              "Colapsan adentro: " + ", ".join(protegidos))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    markdown = "--markdown" in sys.argv
    raiz = args[0] if args else "."
    if not os.path.isdir(raiz):
        sys.exit("No existe el directorio: %s" % raiz)

    R = Reporte()
    bloques = [bloque_estructura, bloque_centinela, bloque_sintaxis,
               bloque_referencias, bloque_series, bloque_padron, bloque_coherencia,
               bloque_codigo, bloque_clientes, bloque_publicado, bloque_instancias,
               bloque_subcuentas, bloque_caminos, bloque_cache, bloque_fiscal,
               bloque_entrega,
               bloque_flujo, bloque_git]
    if "--sin-navegador" not in sys.argv:
        bloques.insert(2, bloque_funcional)
    for fn in bloques:
        try:
            fn(raiz, R)
        except Exception as e:
            R.add(ALERTA, "Auditoría", "El bloque %s falló" % fn.__name__,
                  "%s: %s" % (type(e).__name__, str(e)[:200]))
    print(imprimir(R, markdown))
    return 1 if R.falla() else 0


if __name__ == "__main__":
    sys.exit(main())
