"""Rutas de archivos guardadas en la base: la API de Windows y la de Docker comparten la base,
cada una con su carpeta de datos (en Docker, backend/datos montada en /app/datos)."""

from pathlib import Path

import pytest

from app.adaptadores.archivos_proyecto_local import ArchivosProyectoLocal

ORTO = Path("proyectos") / "509f" / "ortomosaico.tif"


@pytest.fixture
def archivos(tmp_path):
    a = ArchivosProyectoLocal(tmp_path / "datos")
    (tmp_path / "datos" / ORTO).parent.mkdir(parents=True)
    (tmp_path / "datos" / ORTO).write_bytes(b"tif")
    return a


def test_se_guarda_relativa_a_la_carpeta_de_datos(archivos, tmp_path):
    guardada = archivos.para_guardar(tmp_path / "datos" / ORTO)
    assert guardada == "proyectos/509f/ortomosaico.tif"
    assert archivos.resolver(guardada) == tmp_path / "datos" / ORTO


@pytest.mark.parametrize("vieja", [
    r"C:\Users\Daniel\Desktop\DISEÑO DE INVESTIGACIONES 2\backend\datos\proyectos\509f\ortomosaico.tif",
    "/app/datos/proyectos/509f/ortomosaico.tif",
    "C:/otra/carpeta/datos/proyectos/509f/ortomosaico.tif",
])
def test_rutas_absolutas_de_otro_equipo(archivos, tmp_path, vieja):
    """Registros anteriores guardaban la ruta absoluta de la máquina que subió el archivo."""
    assert archivos.resolver(vieja) == tmp_path / "datos" / ORTO


def test_ruta_absoluta_que_existe_se_respeta(archivos, tmp_path):
    real = tmp_path / "datos" / ORTO
    assert archivos.resolver(str(real)) == real


def test_fuera_de_la_carpeta_de_datos_queda_como_esta(archivos, tmp_path):
    otra = tmp_path / "en_otro_lado.tif"
    assert archivos.para_guardar(otra) == str(otra)
