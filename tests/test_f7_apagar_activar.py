"""«apagar» y «activar»: los dueños prenden y apagan el agente escribiéndole por WhatsApp (24/12).

Pedido de Mateo. Como «borrar», la confirmación sale enseguida. Vale para todas las conversaciones
y todas las bandejas, solo lo pueden mandar los dueños y se guarda en la base: un reinicio no lo
vuelve a prender.
"""

import pytest
from langchain_core.messages import AIMessage

from agente.f7.estado import AlmacenEnMemoria, AlmacenSQL
from agente.f7.produccion import AtencionF7
from agente.f7.servidor import BANDEJAS_AL_ACTIVAR, DUENOS_DE_F7, bandejas_al_activar, crear_app_f7, duenos_configurados
from agente.f7.textos import ACK_ACTIVAR, ACK_APAGAR, ACK_BORRAR, SALUDO_INICIAL, comando_de_duenos
from test_chatwoot import TOKEN, esperar, evento
from test_f7_produccion import CanalDeMentira, atencion, config_de_prueba, servidor
from test_f7_turno import ModeloFalso, leer_hojas_falso

ALAN = {"id": 3, "name": "Alan"}
CLIENTE = {"id": 300, "name": "Ana"}


def canal_con_duenos(**mas):
    canal = CanalDeMentira(**mas)
    canal.duenos = ("1", "2", "3")
    return canal


def mandar(web, texto, conversacion=27, quien=ALAN, id_mensaje=None, **mas):
    mandar.n += 1
    return web.post(f"/chatwoot/{TOKEN}", json=evento(texto, conversacion=conversacion, id_mensaje=id_mensaje or 9000 + mandar.n,
                                                      sender=quien, **mas)).json()["estado"]


mandar.n = 0


# --- El comando -------------------------------------------------------------------------------

@pytest.mark.parametrize("texto, comando", [
    ("apagar", "apagar"), ("Apagar", "apagar"), ("APAGAR.", "apagar"), ("apagá", "apagar"), ("apagar agente", "apagar"),
    ("Apagar el bot", "apagar"), ("desactivar", "apagar"),
    ("activar", "activar"), ("Activar!", "activar"), ("activá", "activar"), ("activar el agente", "activar"),
    ("prender", "activar"),
    # Tiene que ser el mensaje entero.
    ("quiero apagar", None), ("apagar la luz", None), ("se puede activar la garantía?", None), ("borrar", None),
    ("hola", None), ("", None), (None, None),
])
def test_el_mensaje_entero_es_el_comando(texto, comando):
    assert comando_de_duenos(texto) == comando


def test_los_duenos_por_defecto_y_por_variable(monkeypatch):
    monkeypatch.delenv("F7_DUENOS", raising=False)
    assert duenos_configurados() == DUENOS_DE_F7 == "1,2,3"
    monkeypatch.setenv("F7_DUENOS", "2, 3")
    assert duenos_configurados() == "2, 3"
    monkeypatch.setenv("F7_DUENOS", "")
    assert duenos_configurados() == ""


def test_solo_un_dueno_puede_mandar_el_comando():
    canal = canal_con_duenos()
    de_alan = canal.traducir(evento("apagar", id_mensaje=1, sender=ALAN))
    de_un_cliente = canal.traducir(evento("apagar", id_mensaje=2, sender=CLIENTE))
    con_foto = evento("apagar", id_mensaje=3, sender=ALAN)
    con_foto["attachments"] = [{"file_type": "image", "data_url": "https://x/y.jpg"}]

    assert canal.comando_de_dueno(de_alan) == "apagar"
    assert canal.comando_de_dueno(de_un_cliente) is None
    assert canal.comando_de_dueno(canal.traducir(con_foto)) is None
    assert canal.comando_de_dueno(canal.traducir(evento("hola", id_mensaje=4, sender=ALAN))) is None


def test_sin_duenos_configurados_nadie_puede():
    canal = CanalDeMentira()
    assert canal.duenos == ()
    assert canal.comando_de_dueno(canal.traducir(evento("apagar", sender=ALAN))) is None


# --- Por el servidor ---------------------------------------------------------------------------

def test_apagar_confirma_y_el_agente_deja_de_contestar_a_todos():
    canal = canal_con_duenos(bandeja_id="1,4")  # WhatsApp y Messenger
    servicio, canal, almacen, modelo, _ = atencion([AIMessage("no debería salir")], canal=canal)

    with servidor(servicio, canal) as web:
        assert mandar(web, "Apagar") == "apagar"
        assert esperar(lambda: canal.mandado() == [("texto", ACK_APAGAR)])
        assert web.get("/salud").json()["activo"] is False
        # Un cliente, otra bandeja, el propio dueño y hasta «borrar»: nada se contesta.
        assert mandar(web, "hola, precio de fundas", quien=CLIENTE) == "apagado"
        assert mandar(web, "hola", quien=CLIENTE, inbox={"id": 4}) == "apagado"
        assert mandar(web, "hola", quien=ALAN) == "apagado"
        assert mandar(web, "borrar", quien=CLIENTE) == "apagado"

    assert canal.mandado() == [("texto", ACK_APAGAR)] and modelo.entradas == []
    assert servicio.apagado() is True and almacen.leer_ajuste("agente") == "apagado"
    assert almacen.cargar("27") is None  # no se guardó nada de esas charlas


def test_activar_confirma_y_vuelve_a_contestar():
    canal = canal_con_duenos()
    servicio, canal, almacen, _, _ = atencion([AIMessage("En qué te puedo ayudar?")], canal=canal)

    with servidor(servicio, canal) as web:
        mandar(web, "apagar")
        assert esperar(lambda: canal.mandado() == [("texto", ACK_APAGAR)])
        assert mandar(web, "activar") == "activar"
        assert esperar(lambda: canal.mandado() == [("texto", ACK_APAGAR), ("texto", ACK_ACTIVAR)])
        assert web.get("/salud").json()["activo"] is True
        assert mandar(web, "hola", quien=CLIENTE) == "recibido"
        assert esperar(lambda: len(canal.mandado()) == 4)

    assert canal.mandado()[2:] == [("texto", SALUDO_INICIAL), ("texto", "En qué te puedo ayudar?")]
    assert almacen.leer_ajuste("agente") == "activo"


def test_el_comando_de_un_cliente_es_un_mensaje_comun():
    canal = canal_con_duenos()
    servicio, canal, _, modelo, _ = atencion([AIMessage("En qué te puedo ayudar?")], canal=canal)

    with servidor(servicio, canal) as web:
        assert mandar(web, "apagar", quien=CLIENTE) == "recibido"
        assert esperar(lambda: len(canal.mandado()) == 2)

    assert servicio.apagado() is False
    assert ("texto", ACK_APAGAR) not in canal.mandado() and len(modelo.entradas) == 1


def test_el_comando_pasa_aunque_la_charla_del_dueno_tenga_humano():
    canal = canal_con_duenos(etiquetas=["humano"])
    servicio, canal, _, _, _ = atencion([], canal=canal)

    with servidor(servicio, canal) as web:
        assert mandar(web, "apagar", etiquetas=["humano"]) == "apagar"
        assert esperar(lambda: canal.mandado() == [("texto", ACK_APAGAR)])
        # «apagar» de un cliente con «humano» sigue ignorado, como cualquier mensaje suyo.
        assert mandar(web, "apagar", quien=CLIENTE, etiquetas=["humano"]) == "ignorado"

    assert canal.escrituras() == []  # el comando no toca la etiqueta ni la asignación


def test_apagar_dos_veces_confirma_las_dos_y_sigue_apagado():
    canal = canal_con_duenos()
    servicio, canal, _, _, _ = atencion([], canal=canal)

    with servidor(servicio, canal) as web:
        mandar(web, "apagar")
        mandar(web, "apagar")
        assert esperar(lambda: canal.mandado() == [("texto", ACK_APAGAR), ("texto", ACK_APAGAR)])

    assert servicio.apagado() is True


def test_con_el_agente_activo_borrar_sigue_andando():
    canal = canal_con_duenos()
    servicio, canal, _, _, _ = atencion([], canal=canal)

    with servidor(servicio, canal) as web:
        assert mandar(web, "borrar") == "borrar"
        assert esperar(lambda: canal.mandado() == [("texto", ACK_BORRAR)])


# --- El estado ---------------------------------------------------------------------------------

def test_apagado_sobrevive_a_un_reinicio(tmp_path):
    ruta = tmp_path / "f7.db"
    primero = AlmacenSQL.sqlite(ruta)
    primero.preparar()
    canal = canal_con_duenos()
    antes = AtencionF7(canal, primero, modelo=ModeloFalso([]), leer_hojas=leer_hojas_falso)
    assert antes.apagado() is False
    assert antes.ejecutar_comando("27", "apagar") == ACK_APAGAR

    # Otro proceso, la misma base: arranca apagado.
    despues = AtencionF7(canal_con_duenos(), AlmacenSQL.sqlite(ruta), modelo=ModeloFalso([AIMessage("no")]),
                         leer_hojas=leer_hojas_falso)
    assert despues.apagado() is True and despues.salud()["activo"] is False
    r = despues.atender("27", "hola")
    assert r.globos == [] and r.detalle["accion"] == "agente_apagado"

    assert despues.ejecutar_comando("27", "activar") == ACK_ACTIVAR
    assert AtencionF7(canal_con_duenos(), AlmacenSQL.sqlite(ruta), modelo=ModeloFalso([]),
                      leer_hojas=leer_hojas_falso).apagado() is False


def test_si_no_se_puede_guardar_no_se_confirma():
    class SinGuardar(AlmacenEnMemoria):
        def guardar_ajuste(self, clave, valor):
            raise RuntimeError("la base no contesta")

    canal = canal_con_duenos()
    servicio = AtencionF7(canal, SinGuardar(), modelo=ModeloFalso([]), leer_hojas=leer_hojas_falso)
    with pytest.raises(RuntimeError):
        servicio.ejecutar_comando("27", "apagar")
    assert canal.mandado() == [] and servicio.apagado() is False


def test_si_no_se_puede_leer_el_estado_el_agente_sigue_atendiendo():
    class SinLeer(AlmacenEnMemoria):
        def leer_ajuste(self, clave):
            raise RuntimeError("la base no contesta")

    servicio = AtencionF7(canal_con_duenos(), SinLeer(), modelo=ModeloFalso([]), leer_hojas=leer_hojas_falso)
    assert servicio.apagado() is False


def test_si_lo_apagan_mientras_piensa_la_respuesta_no_sale():
    canal = canal_con_duenos()
    almacen = AlmacenEnMemoria()

    class ApagaMientrasPiensa(ModeloFalso):
        def invoke(self, mensajes):
            servicio.ejecutar_comando("14", "apagar")
            return super().invoke(mensajes)

    servicio = AtencionF7(canal, almacen, modelo=ApagaMientrasPiensa([AIMessage("En qué te puedo ayudar?")]),
                          leer_hojas=leer_hojas_falso, pausa=0, dormir=lambda _s: None)
    r = servicio.atender("27", "hola")

    assert r.detalle["accion"] == "agente_apagado" and almacen.cargar("27") is None
    # Lo único que salió es la confirmación del comando; la respuesta pensada, no.
    assert canal.mandado() == [] and ("texto", "En qué te puedo ayudar?") not in canal.mandado()


# --- «activar» suma Messenger (30/12) ------------------------------------------------------------
#
# Mateo: los dueños lo prueban por WhatsApp con Messenger apagado y, cuando les parece bien, mandan
# «activar» y empieza a atender también ahí. La bandeja 1 es WhatsApp; la 4, Messenger; la 3, de pruebas.

MESSENGER = {"id": 4}


def en_prueba(respuestas=(), guardado="activo"):
    """El agente como quedó el 30/12: prendido y atendiendo solo WhatsApp."""
    servicio, canal, almacen, modelo, _ = atencion(list(respuestas), canal=canal_con_duenos(al_activar="4"))
    almacen.guardar_ajuste("agente", guardado)
    return servicio, canal, almacen, modelo


def test_mientras_lo_prueban_contesta_por_whatsapp_y_no_por_messenger():
    servicio, canal, _, modelo = en_prueba([AIMessage("En qué te puedo ayudar?")])

    with servidor(servicio, canal) as web:
        assert mandar(web, "hola, precio", conversacion=500, quien=CLIENTE, inbox=MESSENGER) == "ignorado"
        assert mandar(web, "hola") == "recibido"
        assert esperar(lambda: len(canal.mandado()) == 2)
        salud = web.get("/salud").json()

    assert (salud["activo"], salud["bandeja"], salud["se_suman_al_activar"]) == (True, "1", "4")
    assert canal.mandado("500") == [] and len(modelo.entradas) == 1


def test_activar_suma_messenger():
    servicio, canal, _, _ = en_prueba([AIMessage("En qué te puedo ayudar?")])

    with servidor(servicio, canal) as web:
        assert mandar(web, "activar") == "activar"
        assert esperar(lambda: canal.mandado() == [("texto", ACK_ACTIVAR)])
        salud = web.get("/salud").json()
        assert (salud["activo"], salud["bandeja"]) == (True, "1,4")
        assert mandar(web, "hola", conversacion=500, quien=CLIENTE, inbox=MESSENGER) == "recibido"
        assert esperar(lambda: len(canal.mandado("500")) == 2)
        assert mandar(web, "hola", conversacion=501, quien=CLIENTE, inbox={"id": 3}) == "ignorado"

    assert canal.mandado("500") == [("texto", SALUDO_INICIAL), ("texto", "En qué te puedo ayudar?")]


def test_apagar_corta_las_dos_y_activar_las_vuelve_a_prender():
    servicio, canal, _, modelo = en_prueba()

    with servidor(servicio, canal) as web:
        for comando, confirmacion, activo, bandeja in (("activar", ACK_ACTIVAR, True, "1,4"),
                                                       ("apagar", ACK_APAGAR, False, "1"),
                                                       ("activar", ACK_ACTIVAR, True, "1,4")):
            ya = len(canal.mandado())
            assert mandar(web, comando) == comando
            assert esperar(lambda: canal.mandado()[ya:] == [("texto", confirmacion)])
            salud = web.get("/salud").json()
            assert (salud["activo"], salud["bandeja"]) == (activo, bandeja)
            if not activo:
                assert mandar(web, "hola", conversacion=500, quien=CLIENTE, inbox=MESSENGER) == "ignorado"
                assert mandar(web, "hola") == "apagado"

    assert canal.mandado("500") == [] and modelo.entradas == []


def test_el_activar_de_un_cliente_no_suma_messenger():
    servicio, canal, almacen, _ = en_prueba([AIMessage("En qué te puedo ayudar?")])

    with servidor(servicio, canal) as web:
        assert mandar(web, "activar", quien=CLIENTE) == "recibido"
        assert esperar(lambda: len(canal.mandado()) == 2)

    assert canal.bandejas == ("1",) and almacen.leer_ajuste("agente") == "activo"


@pytest.mark.parametrize("bandeja_id, al_activar, antes, despues", [
    ("1", "4", ("1",), ("1", "4")),
    ("1,4", "4", ("1", "4"), ("1", "4")),  # la que ya se atiende siempre no espera a nadie
    ("", "4", (), ()),                     # vacía son todas: sumar una no puede dejar afuera a las demás
    ("1", "", ("1",), ("1",)),
    ("1", None, ("1",), ("1",)),
])
def test_que_bandejas_se_atienden_antes_y_despues_de_activar(bandeja_id, al_activar, antes, despues):
    canal = canal_con_duenos(bandeja_id=bandeja_id, al_activar=al_activar)
    servicio = AtencionF7(canal, AlmacenEnMemoria(), modelo=ModeloFalso([]), leer_hojas=leer_hojas_falso)
    assert servicio.apagado() is False and canal.bandejas == antes
    assert servicio.ejecutar_comando("27", "activar") == ACK_ACTIVAR
    assert canal.bandejas == despues


def test_messenger_sigue_sumado_despues_de_un_reinicio_y_una_bandeja_nueva_espera_su_activar(tmp_path):
    def arrancar(al_activar="4"):
        almacen = AlmacenSQL.sqlite(tmp_path / "f7.db")
        almacen.preparar()
        canal = canal_con_duenos(al_activar=al_activar)
        servicio = AtencionF7(canal, almacen, modelo=ModeloFalso([]), leer_hojas=leer_hojas_falso)
        return servicio, canal, servicio.apagado()

    servicio, canal, _ = arrancar()
    assert canal.bandejas == ("1",)
    servicio.ejecutar_comando("27", "activar")
    assert arrancar()[1].bandejas == ("1", "4")

    servicio, canal, _ = arrancar(al_activar="4,7")  # otro canal, por ejemplo Instagram
    assert canal.bandejas == ("1", "4")
    servicio.ejecutar_comando("27", "activar")
    assert canal.bandejas == ("1", "4", "7")

    servicio.ejecutar_comando("27", "apagar")
    _, canal, apagado = arrancar()
    assert apagado is True and canal.bandejas == ("1",)


def test_si_no_se_puede_guardar_messenger_no_se_suma():
    class SinGuardar(AlmacenEnMemoria):
        def guardar_ajuste(self, clave, valor):
            raise RuntimeError("la base no contesta")

    canal = canal_con_duenos(al_activar="4")
    servicio = AtencionF7(canal, SinGuardar(), modelo=ModeloFalso([]), leer_hojas=leer_hojas_falso)
    with pytest.raises(RuntimeError):
        servicio.ejecutar_comando("27", "activar")
    assert canal.bandejas == ("1",) and canal.mandado() == []


def test_las_bandejas_que_se_suman_por_defecto_y_por_variable(monkeypatch):
    monkeypatch.delenv("F7_BANDEJAS_AL_ACTIVAR", raising=False)
    assert bandejas_al_activar() == BANDEJAS_AL_ACTIVAR == "4,5"  # Messenger e Instagram
    monkeypatch.setenv("F7_BANDEJAS_AL_ACTIVAR", " 4,7 ")
    assert bandejas_al_activar() == "4,7"
    monkeypatch.setenv("F7_BANDEJAS_AL_ACTIVAR", "")
    assert bandejas_al_activar() == ""


@pytest.mark.parametrize("guardado, activo, bandeja", [
    ("activo", True, "1"),      # como está hoy en producción: lo prendió la versión anterior
    ("activo:4,5", True, "1,4,5"),  # después de un «activar»
    ("activo:4", True, "1,4"),  # un «activar» de cuando Instagram no existía: espera el suyo
    ("apagado", False, "1"),
    (None, True, "1"),          # una base nueva
])
def test_el_servidor_arranca_como_quedo_guardado(monkeypatch, guardado, activo, bandeja):
    from fastapi.testclient import TestClient

    for variable in ("CHATWOOT_BANDEJA_ID", "F7_BANDEJAS_AL_ACTIVAR"):
        monkeypatch.delenv(variable, raising=False)
    almacen = AlmacenEnMemoria()
    if guardado:
        almacen.guardar_ajuste("agente", guardado)
    config = config_de_prueba(chatwoot_url="https://chatwoot.ejemplo.com", chatwoot_token="falso", chatwoot_cuenta_id="1")

    with TestClient(crear_app_f7(config, modelo=ModeloFalso([]), almacen=almacen, leer_hojas=leer_hojas_falso)) as web:
        salud = web.get("/salud").json()
        ajeno = mandar(web, "hola", conversacion=500, quien=CLIENTE, inbox={"id": 3})

    assert (salud["activo"], salud["bandeja"], salud["se_suman_al_activar"]) == (activo, bandeja, "4,5")
    assert ajeno == "ignorado"


def test_activar_suma_messenger_e_instagram_y_apagar_corta_los_dos(monkeypatch):
    """Pedido de Mateo del 30/12: con «activar» el agente empieza a atender en los dos."""
    monkeypatch.delenv("F7_BANDEJAS_AL_ACTIVAR", raising=False)
    canal = canal_con_duenos(bandeja_id="1", al_activar=bandejas_al_activar())
    servicio, canal, almacen, _, _ = atencion([AIMessage("En qué te puedo ayudar?")], canal=canal)

    with servidor(servicio, canal) as web:
        assert mandar(web, "hola", conversacion=500, quien=CLIENTE, inbox={"id": 5}) == "ignorado"
        mandar(web, "activar")
        assert esperar(lambda: canal.mandado() == [("texto", ACK_ACTIVAR)])
        assert web.get("/salud").json()["bandeja"] == "1,4,5"
        assert almacen.leer_ajuste("agente") == "activo:4,5"

        # Un cliente de Instagram ya recibe su respuesta; la bandeja de pruebas sigue afuera.
        assert mandar(web, "hola", conversacion=501, quien=CLIENTE, inbox={"id": 5}) == "recibido"
        assert esperar(lambda: canal.mandado("501") == [("texto", SALUDO_INICIAL), ("texto", "En qué te puedo ayudar?")])
        assert mandar(web, "hola", conversacion=502, quien=CLIENTE, inbox={"id": 3}) == "ignorado"

        mandar(web, "apagar")
        assert esperar(lambda: canal.mandado()[-1] == ("texto", ACK_APAGAR))
        assert web.get("/salud").json()["bandeja"] == "1"
        for bandeja in (4, 5):
            assert mandar(web, "hola", conversacion=503, quien=CLIENTE, inbox={"id": bandeja}) in ("ignorado", "apagado")
