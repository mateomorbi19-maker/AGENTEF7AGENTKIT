"""El catálogo de WhatsApp en lugar de las fotos. Pedido de Mateo del 31/12/2026 (es guion).

«Cuando le pregunten sobre diseños, pasa directamente el catálogo. Las fotos no van más. Siempre que
pregunten sobre diseños o pregunten sobre qué color puedo elegir o qué diseños tienen disponibles,
catálogo, de una.» El mensaje, tal cual, es `textos.MENSAJE_CATALOGO` (se toma del guion).

`pedido` lee el mensaje del cliente y dice si lo pide y qué más trae:
- «solo»: no trae nada más. El turno contesta con el mensaje del catálogo, sin el modelo.
- «con_mas»: trae otra cosa (el vehículo, el precio, una elección, otra pregunta). El catálogo va
  primero y el turno sigue con lo demás, que es lo que queda en `resto`.
- None: no lo pide. Lo que el código no reconozca lo resuelve el modelo con el guion: si escribe el
  link o quiere mandar fotos, el turno lo cambia por el mismo mensaje.

En las charlas reales los clientes casi no dicen «diseños»: dicen «modelos» («qué modelos tienen»).
Cuenta igual, salvo que hable de modelos de autos. Lógica pura: no manda nada.
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

from .salida import MARCA_MEMORIA, _plano, _sin_oraciones

_A = re.ASCII


class Pedido(NamedTuple):
    tipo: str | None
    resto: object


# -- Las palabras ---------------------------------------------------------------------------------
# Con las faltas con que escriben los clientes: «diseñosv», «diceños», «catalago», «colorez».
_DISENOS = r"d[ie][sc]e(?:ni?|gn|nn)o?[sz]+[a-z]?"
_COLORES = r"col(?:or|ro|r)e?[sz]+|tonos|tonalidades"
_MODELOS = r"mode?los+"
_CATALOGO = r"cat[ao]l[oa]?gu?[oe]?s?|muestrarios?"
_DISENO = r"d[ie][sc]e(?:ni?|gn|nn)o"
_COLOR = r"color|tono"
_COSAS = f"(?:{_DISENOS}|{_COLORES}|{_MODELOS}|{_CATALOGO}|(?:carta|paleta|gama) de (?:{_COLORES}))"
_COSA = f"(?:{_COSAS}|{_DISENO}|{_COLOR})"
_NOMBRE_DE_DISENO = r"(?:baston(?:es)?|vip|hexagonal(?:es)?|hexagonos?|diamantes?|ultra)"
_NOMBRE_DE_COLOR = (r"(?:negr[oa]s?|gris(?:es)?|roj[oa]s?|azul(?:es)?|beige|beis|marron(?:es)?|blanc[oa]s?|bordo|suela"
                    r"|camel|habano|chocolate|tostado|crema|verdes?|amarill[oa]s?|naranjas?|celestes?|violetas?)")
# «diseños y colores», «catálogo de diseños», «tonos de marrón».
_LISTA = (r"(?:\s*(?:,|/|\by\b|\be\b|\bo\b|\bcon\b|\bde\b)\s*(?:(?:los|las|el|la|sus|tus|que|de|en|otros|distintos) )*"
          + _COSA + r"\b| de " + _NOMBRE_DE_COLOR + r"\b)*")
_HAY = (r"(?:hay|haya|tenes|tenas|tienen|tengas|tengan|tenga|tendras|tendran|tendrias|tendrian|manejan|manejas"
        r"|trabajan|trabajas|hacen|haces|ofrecen|ofreces|venden|vendes|vienen|viene|existen|disponibles?|posibles)")
_ELEGIR = r"(?:elegir|escoger|seleccionar|elijo|eligo)"
_PUEDO = r"(?:puedo|podria|podemos|puede|podes|se pueden?|se podria)"
# «…que tienen disponibles», «…las hacen», «…puedo elegir».
_COLA = (r"(?: (?:que )?(?:(?:las?|los?|se|me) )?(?:" + _HAY + r"|" + _PUEDO + r"(?: (?:" + _ELEGIR
         + r"|hacer|pedir|ver)(?:las?|los?)?\b)?|son\b(?! (?:el|la|los|las|de)\b)))*")
_FOTOS = r"(?:fotos?|fotitos?|imagen(?:es)?)"
# Pedir o querer ver algo. «Envío» y «mandaron» no piden nada.
_PEDIR = (r"(?:mostr(?:a|as|ame|arme|ar|en|enme|arias|anos|ale)|muestr(?:a|as|ame|en|enme|e|es|eme)"
          r"|mand(?:a|as|e|ame|arme|ar|en|enme|arias|anos|ale)|pas(?:a|as|e|ame|arme|ar|en|enme|arias|ale|anos)"
          r"|envi(?:a|as|e|ame|arme|ar|en|enme|arias|ale)|compart(?:i|is|ime|ir|irme|en)|dame|darme|das"
          r"|ensen(?:a|as|ame|arme|ar|en|enme)"
          r"|ver|veo|conocer|mirar|saber|tenes|tienen|tendras|tendran|tendrias|tendrian|hay|habra"
          r"|quiero|kiero|quisiera|queria|necesito|necesitaria|busco|recibir|manejan|trabajan"
          r"|" + _ELEGIR + r")")
_EN_EL_MEDIO = (r"(?:(?:para ver|me|nos|te|los|las|el|la|lo|un|una|unos|unas|algun|alguna|algunos|algunas|mas|otro"
                r"|otra|otros|otras|todo|todos|todas|sus|tus|su|tu|de|del|con|que|cuales|son|" + _FOTOS
                + r"|link|pagina|variedad|tipos?|clases?|opciones|distintos|diferentes|por|favor|porfa|porfavor|ahora|algo"
                r"|bien|y|o|e|a|ver|saber|conocer|mirar|elegir|poder|tenes|tienen|hay|cuantos) ){0,8}?")

_OTRO_COLOR = r"(?:(?: (?:y|e|o|con)|,)? " + _NOMBRE_DE_COLOR + r"\b)*"

# -- Las formas de pedirlo --------------------------------------------------------------------------
_ANTES = r"(?<![a-z0-9])(?:(?:en|de|con|a) )?"
_FORMAS = tuple(re.compile(p, _A) for p in (
    # «qué diseños tienen disponibles?», «q colores hay», «en qué colores vienen», «qué tipos de diseño»
    _ANTES + r"(?:que|q|k|ke|qe) (?:(?:otros?|otras?|mas|tipos? de|clases? de|variedad de|opciones de|distintos"
    r"|diferentes|cantidad de) ){0,3}(?:" + _COSAS + r"|(?<=s de )" + _COSA + r")\b" + _LISTA + _COLA,
    # «cuáles son los diseños», «cuántos colores tienen», «cómo son los modelos»
    _ANTES + r"(?:cual(?:es)?|cuantos|cuantas|como(?= (?:son|serian)))(?: (?:son|serian|es|seria|tenes|tienen|hay))?"
    r"(?: (?:los|las|el|tus|sus|todos|otros))* " + _COSAS + r"\b" + _LISTA + _COLA,
    # «los diseños cuáles son»
    r"\b(?:(?:los|las|tus|sus) )?" + _COSAS + r"\b" + _LISTA + r" (?:cual(?:es)?|como) (?:son|serian)\b",
    # «qué color puedo elegir?», «q color tienen», «qué modelo de funda tienen»
    _ANTES + r"(?:que|q|k|ke|cual) (?:otro )?(?:" + _DISENO + r"|" + _COLOR + r"|modelo)(?: (?:de (?:las |la )?fundas?))?"
    r"(?= (?:(?:las?|los?|se) )?(?:" + _HAY + r"|" + _PUEDO + r"|" + _ELEGIR + r")\b)" + _COLA,
    # «el color se puede elegir?», «el diseño lo elijo yo?»
    r"\b(?:(?:el|la|los|las) )?" + _COSA + r"\b" + _LISTA + r" (?:(?:tambien|lo|los|las) )*(?:se pued(?:e|en) (?:" + _ELEGIR
    + r"|ver)|(?:puedo )?" + _ELEGIR + r" yo|(?:puedo )?" + _ELEGIR + r"(?=[^.!\n]*\?))\b",
    # «tenés algún diseño para mostrarme?», «hay otro color?»
    r"\b(?:me |nos )?" + _PEDIR + r" (?:algun|otro|mas) (?:tipo de )?(?:" + _DISENO + r"|" + _COLOR + r"|modelo)\b",
    # «mandame los modelos», «tenés algunos modelos para ver», «si tienen alguna foto para ver los diseños»
    r"\b(?:me |nos )?" + _PEDIR + r" " + _EN_EL_MEDIO + _COSAS + r"\b" + _LISTA + _COLA,
    # «quiero elegir color», «puedo elegir el diseño?», «ver el color»
    r"\b(?:(?:como|donde|quiero|quisiera|queria|" + _PUEDO + r") )?(?:ver|" + _ELEGIR + r") (?:(?:el|la|los|mi|un|entre) )?"
    + _COSA + r"\b" + _LISTA + _COLA,
    # «los colores que tienen», «todos los diseños que tengas», «colores disponibles?», «diseños qué hay?»
    r"\b(?:(?:los|las|todos|tus|sus|unos|algunos|otros|mas) )*" + _COSAS + r"\b" + _LISTA
    + r" (?:(?:que|cuales) )?(?:(?:las?|los?|se) )?" + _HAY + r"\b" + _COLA,
    # «lo tienen en rojo?», «tenés en color marrón?», «hay en otro color?»
    r"\b(?:(?:me )?(?:lo|la|los|las) )?(?:tenes|tienen|hay|tendras|tendrian|habra|consigo)(?: (?:las|los|la|lo|fundas?"
    r"|algo|alguna|algun|una|uno|tambien|cuero|disenos?))* en (?:(?:otros?|el) )?(?:cuero )?(?:color(?:es)? )?(?:"
    + _NOMBRE_DE_COLOR + r"|(?<=otro )color|(?<=otros )colores)\b" + _OTRO_COLOR,
))
# Lo mismo con «vienen», «se puede» o «las hacen»: vale solo si lo pregunta («mi auto viene en negro»).
_FORMA_CON_PREGUNTA = re.compile(
    r"\b(?:vienen?|se pueden?(?: hacer| pedir| elegir)?|pueden? ser|podrian? ser|(?:me )?(?:las?|los?) (?:hacen|haces|harian)"
    r")(?: (?:las|los|fundas|tambien))* en (?:(?:otros?|el) )?(?:cuero )?(?:color(?:es)? )?(?:" + _NOMBRE_DE_COLOR
    + r"|(?<=otro )color|(?<=otros )colores)\b" + _OTRO_COLOR + r"(?=[^.!\n]*\?)", _A)
# «Qué color me recomendás?»: además del catálogo se le contesta (el guion asesora el color).
_CONSEJO = re.compile(
    r"\b(?:que|q|cual) (?:" + _COSA + r")(?: de fundas?)? (?:(?:me|nos|le|te) )?(?:recom\w+|aconsej\w+|conviene\w*|queda\w*"
    r"|va|van|iria|combina\w*|usarias|pondrias|elegirias|sugeris)\b", _A)
# Fotos de los diseños o de los colores: ya no hay fotos, va el catálogo.
_MUESTRA = r"(?:" + _COSA + r"|" + _NOMBRE_DE_DISENO + r")"
_CON_FOTO = (
    re.compile(r"\b(?:(?:me |nos )?" + _PEDIR + r" " + _EN_EL_MEDIO + r")?" + _FOTOS + r"\b[^.?!,;\n]{0,50}?\b" + _MUESTRA
               + r"\b(?:(?:,| y| o| e) (?:(?:el|la|los|del|de) )*" + _MUESTRA + r"\b)*" + _LISTA + _COLA, _A),
    re.compile(r"\b(?:(?:de|del|los|las|el) )*" + _MUESTRA + r"\b[^.?!;\n]{0,70}?\b" + _FOTOS + r"\b", _A),
)
_PIDE_O_TIENE = re.compile(r"\b" + _PEDIR + r"\b", _A)

# Una cláusula que es solo eso: «modelos», «los colores», «fotos de los diseños», «y otros colores».
_SUELTO = re.compile(
    r"\W*(?:(?:y|o|e|pero|de|del|en|el|los|las|unos|algunos|mas|otros|todos|" + _FOTOS + r"|carta|gama|lista|tus|sus|tambien"
    r"|digo) )*(?P<cosa>" + _COSAS + r"|(?:otro|mas) (?:" + _COLOR + r"|" + _DISENO + r")|(?:" + _COLOR + r"|" + _DISENO
    + r")(?=\W*\?))"
    r"(?: (?:de|para|en|disponibles?|posibles|las|los|tus|sus|tu|la|el|fundas?|a medida|tipo tapizados?|alfombras?"
    r"|cubre ?volantes?|digo|por favor|porfa(?:vor)?|gracias))*\W*", _A)
_CORTE = re.compile(r"[,;:.!?\n()]+|\s+(?:y|e|o|u|mas)\s+", _A)
_CORTE_FUERTE = re.compile(r"[,;:.!?\n()]", _A)

# -- Lo que no es pedirlo ---------------------------------------------------------------------------
# Se miran en la cláusula del pedido, hasta donde termina.
_NO_LO_PIDE = tuple(re.compile(p, _A) for p in (
    # No lo quiere, o no se le abre.
    r"\bno (?:me )?(?:quiero|quisiera|hace falta|necesito|mand\w+|pas\w+|envi\w+|muestr\w+|interesa\w*|importa\w*)\b",
    r"\bno (?:me |se |lo |la |los |las )*(?:abr\w+|carg\w+|anda|funciona|deja|aparece\w*|puedo|pude|logro)\b",
    # Ya lo vio, u opina de lo que vio.
    r"\b(?:ya )?(?:vi|mire|estuve (?:viendo|mirando)|entre|revise)\b",
    r"\b(?:(?!gustarian?\b|encantaria\b)(?:gust|encant)\w+|prefier\w*|me quedo|elegi|lind[oa]s?|herm\w+|bonit[oa]s?)\b",
    # Va a pasar a verlos, o lo deja para después.
    r"\b(?:voy|vamos|ir|ire|iria|acerco|acercar\w*|visitar\w*|visito|despues|tengo que)\b",
    r"\bpaso (?:asi|a|y|por|el|la|manana|mas|un)\b|(?<!me )\b(?:puedo|podria|quiero|quisiera|podemos) pasar\b",
    # El del video o el de la foto.
    r"\b(?:que|cual) " + _COSA + r" (?:es|era|son|eran)\b",
))
# «Quiero los colores negro y gris», «el color rojo»: elige, y el color viene después.
_ELIGE = re.compile(r"\b" + _COSA + r"(?: en)?(?: color)? (?:" + _NOMBRE_DE_COLOR + r"|" + _NOMBRE_DE_DISENO + r")\b", _A)
_QUIERE = re.compile(r"\b(?:quiero|quisiera|queria|prefiero|elijo|eligo|va|van)\b(?! (?:ver|saber|conocer|mirar|elegir)\b)", _A)
# «Modelos» de autos: «para qué modelos hacen», «todos los modelos», «modelos de Hilux», «modelos 2015».
_MODELOS_DE_AUTOS = (
    re.compile(r"\bpara (?:que|cuales|cual|todos|todos los|los|esos|estos|otros|algunos|distintos)(?: los)? $"
               r"|\b(?:trabaj|manej|hac|cubr)(?:an|en|as|es) (?:con )?todos (?:los )?$", _A),
    re.compile(r"^ (?:de (?!(?:las |la |tus |sus )?(?:fundas?|forros?|disen|dicen|cubre|tapiza|alfombra|asiento|butaca|cuero|color))"
               r"|\d|(?:nuevos|viejos|anteriores|desde|hasta|antiguos)\b)", _A),
)

# -- Lo que puede quedar al lado sin ser otro pedido --------------------------------------------------
_CORTESIA = frozenset("""
    hola ola holis buenas buenos buen dia dias tarde tardes noche noches que tal como estas esta estan andas andan va todo
    bien gracias grasias graciass muchas porfa porfavor favor por disculpa disculpe perdon amigo amiga che si sii sip ok
    oka okey dale bueno listo perfecto genial claro joya barbaro buenisimo excelente ah aja y e o pero entonces ahora
    tambien igual consulta pregunta una de nuevo
""".split())
_COMPLEMENTO = _CORTESIA | frozenset("""
    a al del en con para las los la el lo un unos unas mi mis tu tus su sus se me te nos es son q cual cuales donde esto
    quiero quisiera queria necesito gustaria puedo podria podrias podes pueden podrian podras puede saber ver conocer
    consultar mirar mostrar mostrame mandame mandar manda pasame pasar pasas pasa enviar enviame tenes tienen hay hacen
    disponibles disponible posibles vez otra otros aca aqui algo asi nomas solo cosas
    funda fundas forro forros medida medidas tipo tapizado tapizados alfombra alfombras termoformada termoformadas
    cubrevolante cubrevolantes cubre volante volantes asiento asientos butaca butacas producto productos articulo
    articulos trabajo trabajos foto fotos fotitos imagen imagenes negro negra gris rojo roja costura costuras digo
    info informacion mas link whatsapp wpp pagina web instagram ig facebook internet lado lugar alguna algun algunas
    algunos mostrarme mostrarnos elegir elijo elegirlos verlos verlas veo gusta gustan guste gustaria interesa
    interesaria encantaria cuero
""".split())
_RX_PALABRA = re.compile(r"[a-z0-9]+")
_MARCA = "\x01"


def _llano(original: str) -> str:
    """Minúsculas y sin tildes, con el mismo largo que el original: las posiciones coinciden."""
    salida = []
    for c in original:
        base = "".join(x for x in unicodedata.normalize("NFD", c) if unicodedata.category(x) != "Mn").lower()
        salida.append(base[0] if base else " ")
    return "".join(salida)


def _clausula(llano: str, desde: int, hasta: int) -> str:
    """El tramo con lo que tiene delante en su cláusula, hasta la coma o el punto."""
    cortes = [m.end() for m in _CORTE_FUERTE.finditer(llano, 0, desde)]
    return llano[cortes[-1] if cortes else 0:hasta]


def _vale(llano: str, desde: int, hasta: int) -> bool:
    clausula = _clausula(llano, desde, hasta)
    if any(rx.search(clausula) for rx in _NO_LO_PIDE):
        return False
    if _QUIERE.search(clausula) and _ELIGE.search(llano, desde, hasta + 20):
        return False
    for m in re.finditer(r"\b" + _MODELOS + r"\b", llano[desde:hasta], _A):
        antes, despues = llano[:desde + m.start()], llano[desde + m.end():]
        if _MODELOS_DE_AUTOS[0].search(antes) or _MODELOS_DE_AUTOS[1].search(despues):
            return False
    return True


def _oracion(llano: str, desde: int) -> str:
    inicio = max(llano.rfind(c, 0, desde) for c in ".?!\n") + 1
    fin = min((p for p in (llano.find(c, desde) for c in ".?!\n") if p >= 0), default=len(llano))
    return llano[inicio:fin]


def _tramos_del_pedido(llano: str) -> list[tuple[int, int]]:
    tramos = [m.span() for rx in (*_FORMAS, _FORMA_CON_PREGUNTA) for m in rx.finditer(llano)]
    for rx in _CON_FOTO:
        for m in rx.finditer(llano):
            oracion = _oracion(llano, m.start())
            if _PIDE_O_TIENE.search(oracion) or re.search(r"^\W*(?:(?:y|pero|las|los|unas) )*" + _FOTOS + r"\b", m.group(0), _A):
                tramos.append(m.span())
    # Las cláusulas que son solo eso, entre comas o «y».
    inicio = 0
    for corte in [*_CORTE.finditer(llano), None]:
        fin = corte.start() if corte else len(llano)
        # El signo de pregunta que la cierra cuenta: «color?» pregunta, «color» no.
        hasta = fin + 1 if corte and corte.group(0).startswith("?") else fin
        m = _SUELTO.fullmatch(llano, inicio, hasta)
        if m:
            tramos.append((inicio + len(llano[inicio:fin]) - len(llano[inicio:fin].lstrip()), fin))
        inicio = corte.end() if corte else fin
    buenos = sorted(t for t in tramos if t[1] > t[0] and _vale(llano, *t))
    unidos: list[tuple[int, int]] = []
    for a, b in buenos:
        if unidos and a <= unidos[-1][1]:
            unidos[-1] = (unidos[-1][0], max(b, unidos[-1][1]))
        else:
            unidos.append((a, b))
    return unidos


def _lo_demas(original: str, llano: str, tramos: list[tuple[int, int]]) -> str:
    """El mensaje sin lo que pide el catálogo. Vacío si solo queda el saludo, un «gracias» o de qué fundas habla."""
    texto = plano = ""
    fin = 0
    for a, b in tramos:
        texto, plano, fin = texto + original[fin:a] + _MARCA, plano + llano[fin:a] + _MARCA, b
    texto, plano = texto + original[fin:], plano + llano[fin:]
    partes, algo_mas, inicio = [], False, 0
    for corte in [*re.finditer(r"[,;:.!?\n()]+|\s+(?:y|e|o|u|mas)\s+", plano, _A), None]:
        fin = corte.start() if corte else len(plano)
        separador = texto[fin:corte.end()] if corte else ""
        clausula, palabras = texto[inicio:fin], _RX_PALABRA.findall(plano[inicio:fin])
        inicio = corte.end() if corte else fin
        if _MARCA in clausula:
            if all(p in _COMPLEMENTO for p in palabras):
                partes.append(" ")
                continue
            clausula, separador = clausula.replace(_MARCA, " "), separador.replace("?", " ")
            algo_mas = True
        elif not all(p in _CORTESIA for p in palabras):
            algo_mas = True
        partes.append(clausula + separador)
    if not algo_mas:
        return ""
    quedo = re.sub(r"[ \t]+", " ", "".join(partes))
    quedo = re.sub(r"^(?:[\s,;:.]|(?:y|e|o)\s)+", "", quedo, flags=re.I)
    return re.sub(r"(?:[\s,;:]|\s(?:y|e|o|y si|si))+$", "", quedo, flags=re.I)


def pedido(texto) -> Pedido:
    """Si el cliente pide el catálogo (diseños, colores, modelos) y qué más dice el mensaje."""
    if not isinstance(texto, str) or not texto.strip():
        return Pedido(None, texto)
    original = unicodedata.normalize("NFC", texto)
    llano = _llano(original)
    tramos = _tramos_del_pedido(llano)
    consejo = _CONSEJO.search(llano)
    if consejo:
        tramos = [t for t in tramos if t[1] <= consejo.start() or t[0] >= consejo.end()]
    elif not tramos:
        return Pedido(None, texto)
    resto = _lo_demas(original, llano, tramos) if tramos else original
    return Pedido("con_mas" if consejo or resto else "solo", resto)


def demas(texto):
    """Lo que el mensaje trae además del pedido del catálogo: el mensaje entero, si no lo pide."""
    return pedido(texto).resto


# -- El link que no se abre -------------------------------------------------------------------------
_NO_SE_ABRE = re.compile(
    r"\bno (?:me |se |lo |la )*(?:abr[eio]\w*|carg[ao]\w*|anda|funciona|deja (?:entrar|abrir|ver)|aparece nada)\b"
    r"|\bno (?:lo |la )?(?:puedo|pude|logro) (?:abrir|entrar)\w*|\bno (?:lo |la )(?:puedo|pude|logro) ver\b", _A)


def no_se_abre(texto) -> bool:
    """«No me abre el link», «no me carga el catálogo», «no puedo entrar». De un video, no cuenta."""
    plano = _plano(texto) if isinstance(texto, str) else ""
    return bool(_NO_SE_ABRE.search(plano)) and not re.search(r"\bvideos?\b", plano)


# -- Lo que escribe el modelo -------------------------------------------------------------------------
_LO_NOMBRA = re.compile(r"\b(?:catalogos?|link|disenos?|colores|modelos|fotos?|imagenes)\b", _A)
_LO_ANUNCIA = re.compile(
    r"\b(?:te|les?) (?:(?:lo|la|los|las) )?(?:mando|envio|paso|muestro|dejo|comparto|adjunto|mande|envie|pase|deje|comparti)\b"
    r"|\b(?:voy|vamos) a (?:mandar|enviar|pasar|mostrar|compartir)\w*"
    r"|\b(?:aca|ahi|abajo|arriba) (?:te )?(?:va|van|tenes|mando|mande|dejo|deje|envio|envie|paso|pase)\b", _A)
# «En el catálogo podés ver todos los colores»: del catálogo ya habla su mensaje.
_MANDA_A_MIRARLO = re.compile(r"\b(?:catalogos?|link)\b", _A), re.compile(
    r"\b(?:mira\w*|fijate|ver|vas a ver|encontr\w+|elegi\w*|ingres\w+|entra\w*)\b", _A)


def es_solo_el_mensaje(texto, mensaje: str) -> bool:
    return isinstance(texto, str) and _plano(texto) == _plano(mensaje)


def esta_en(texto, mensaje: str, link: str) -> bool:
    """¿El texto trae el link del catálogo o la frase de su mensaje?"""
    if not isinstance(texto, str) or not texto:
        return False
    cuerpo = texto.split(MARCA_MEMORIA)[0]
    return link in cuerpo or any(r in _plano(cuerpo) for r in _renglones(mensaje))


def _renglones(mensaje: str) -> set:
    """Los renglones del mensaje, sin el link."""
    return {_plano(r) for r in mensaje.split("\n") if _plano(r) and "://" not in r}


def sin_el_catalogo(texto, mensaje: str, link: str, ya_sale: bool = False) -> tuple[object, bool]:
    """El texto del modelo sin el mensaje del catálogo, y si lo había escrito.

    El mensaje lo manda el turno, tal cual y en un solo globo. Se saca el link, las frases del mensaje
    y, si el catálogo sale en este turno, las que lo anuncian («Te paso el catálogo:») o avisan de fotos
    y diseños que no salieron («Ahí te mandé los diseños disponibles»).
    """
    esta = esta_en(texto, mensaje, link)
    if not esta and not ya_sale:
        return texto, False
    renglones = _renglones(mensaje)

    def sobra(oracion, _i, _todas) -> bool:
        plana = _plano(oracion)
        if link in oracion or any(r in plana for r in renglones):
            return True
        return "?" not in oracion and bool(
            (_LO_NOMBRA.search(plana) and _LO_ANUNCIA.search(plana)) or all(rx.search(plana) for rx in _MANDA_A_MIRARLO))

    return _sin_oraciones(texto, sobra), esta
