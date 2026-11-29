"""Tests para puente/consejo.py: consejo de IAs por API."""

import pytest

from puente import consejo, privacidad, registro


class TestConsejo:
    
    def test_dos_modelos_responden(self, tmp_path, monkeypatch):
        """Dos modelos responden: dos respuestas y un archivo .md en la bandeja."""
        # Mock de privacidad en el módulo consejo donde se usa
        monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": (proyecto, "permite_nube"))
        monkeypatch.setattr(consejo, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
        
        # Mock de nvidia_chat en el módulo consejo
        def mock_nvidia_chat(prompt, modelo="", sistema="", tiempo_max=300):
            return f"Crítica de {modelo}: el código necesita tests."
        
        monkeypatch.setattr(consejo, "nvidia_chat", mock_nvidia_chat)
        
        # Redirigir BANDEJA, DATOS y RAIZ a tmp_path
        bandeja_path = tmp_path / "bandeja"
        monkeypatch.setattr(consejo, "BANDEJA", bandeja_path)
        monkeypatch.setattr(registro, "DATOS", tmp_path)
        monkeypatch.setattr(consejo, "RAIZ", tmp_path)
        # También el CONFIG para que use max_palabras del test
        monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 250)
        
        resultado = consejo.consultar("¿Cómo mejorar este código?", "proyecto_test", 
                                      modelos=["nvidia/modelo1", "nvidia/modelo2"])
        
        assert resultado["proyecto"] == "proyecto_test"
        assert len(resultado["respuestas"]) == 2
        assert all(not r["error"] for r in resultado["respuestas"])
        assert all(r["texto"] for r in resultado["respuestas"])
        assert all(r["segundos"] >= 0 for r in resultado["respuestas"])
        
        # Verificar archivo .md en bandeja (archivo ya es relativo a RAIZ=tmp_path)
        archivo_path = tmp_path / resultado["archivo"]
        assert archivo_path.exists()
        contenido = archivo_path.read_text(encoding="utf-8")
        assert "¿Cómo mejorar este código?" in contenido
        assert "Crítica de nvidia/modelo1: el código necesita tests." in contenido
        assert "Crítica de nvidia/modelo2: el código necesita tests." in contenido
        assert "pendiente de Claude" in contenido
        
        # Verificar registro en BD
        con = registro.conectar()
        consultas = registro.consultas(con)
        assert len(consultas) == 1
        assert consultas[0]["proyecto"] == "proyecto_test"
        assert "Consejo:" in consultas[0]["asesor"]
        assert consultas[0]["decision"] == "pendiente de Claude"
    
    def test_uno_falla_otro_llega(self, tmp_path, monkeypatch):
        """Uno falla: la otra respuesta llega y el fallo aparece en su 'error'."""
        monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": (proyecto, "permite_nube"))
        monkeypatch.setattr(consejo, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
        
        def mock_nvidia_chat(prompt, modelo="", sistema="", tiempo_max=300):
            if modelo == "nvidia/modelo_falla":
                raise RuntimeError("Timeout en la API")
            return f"Crítica de {modelo}: todo bien."
        
        monkeypatch.setattr(consejo, "nvidia_chat", mock_nvidia_chat)
        bandeja_path = tmp_path / "bandeja"
        monkeypatch.setattr(consejo, "BANDEJA", bandeja_path)
        monkeypatch.setattr(registro, "DATOS", tmp_path)
        monkeypatch.setattr(consejo, "RAIZ", tmp_path)
        monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 250)
        
        resultado = consejo.consultar("Pregunta test", "proyecto_test",
                                      modelos=["nvidia/modelo_ok", "nvidia/modelo_falla"])
        
        assert len(resultado["respuestas"]) == 2
        ok = next(r for r in resultado["respuestas"] if r["modelo"] == "nvidia/modelo_ok")
        falla = next(r for r in resultado["respuestas"] if r["modelo"] == "nvidia/modelo_falla")
        
        assert not ok["error"]
        assert ok["texto"] == "Crítica de nvidia/modelo_ok: todo bien."
        assert falla["error"] == "Timeout en la API"
        assert falla["texto"] == ""
        
        # Archivo .md contiene ambos
        archivo_path = tmp_path / resultado["archivo"]
        contenido = archivo_path.read_text(encoding="utf-8")
        assert "Crítica de nvidia/modelo_ok: todo bien." in contenido
        assert "**Error:** Timeout en la API" in contenido
    
    def test_todos_fallan(self, tmp_path, monkeypatch):
        """Todos fallan: RuntimeError con los errores."""
        monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": (proyecto, "permite_nube"))
        monkeypatch.setattr(consejo, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
        
        def mock_nvidia_chat(prompt, modelo="", sistema="", tiempo_max=300):
            raise RuntimeError(f"Fallo de {modelo}")
        
        monkeypatch.setattr(consejo, "nvidia_chat", mock_nvidia_chat)
        monkeypatch.setattr(consejo, "BANDEJA", tmp_path / "bandeja")
        monkeypatch.setattr(registro, "DATOS", tmp_path)
        monkeypatch.setattr(consejo, "RAIZ", tmp_path)
        monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 250)
        
        with pytest.raises(RuntimeError) as exc:
            consejo.consultar("Pregunta test", "proyecto_test",
                              modelos=["nvidia/modelo1", "nvidia/modelo2"])
        
        assert "Todos los modelos fallaron" in str(exc.value)
        assert "modelo1: Fallo de nvidia/modelo1" in str(exc.value)
        assert "modelo2: Fallo de nvidia/modelo2" in str(exc.value)
    
    def test_proyecto_solo_local_usa_ollama(self, tmp_path, monkeypatch):
        """Proyecto solo_local: solo se llama a ollama_chat con los modelos locales, nunca a nvidia_chat."""
        monkeypatch.setattr(consejo, "privacidad", lambda proyecto="", ruta="": ("secreto", "solo_local"))
        monkeypatch.setattr(consejo, "exigir_para_cliente", lambda proyecto, ruta="": proyecto)
        
        llamadas_nvidia = []
        llamadas_ollama = []
        
        def mock_nvidia_chat(prompt, modelo="", sistema="", tiempo_max=300):
            llamadas_nvidia.append(modelo)
            raise RuntimeError("No debería llamarse")
        
        def mock_ollama_chat(prompt, modelo="", sistema="", formato_json=False, tiempo_max=600):
            llamadas_ollama.append(modelo)
            return f"Crítica local de {modelo}: usa tipos."
        
        monkeypatch.setattr(consejo, "nvidia_chat", mock_nvidia_chat)
        monkeypatch.setattr(consejo, "ollama_chat", mock_ollama_chat)
        monkeypatch.setattr(consejo, "BANDEJA", tmp_path / "bandeja")
        monkeypatch.setattr(registro, "DATOS", tmp_path)
        monkeypatch.setattr(consejo, "RAIZ", tmp_path)
        # Config local models
        monkeypatch.setitem(consejo.CONFIG["consejo"], "modelos_locales", ["qwen2.5-coder:7b"])
        monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 250)
        
        # Pasar modelos de nube: deben ser ignorados
        resultado = consejo.consultar("Pregunta test", "secreto",
                                      modelos=["nvidia/modelo1", "nvidia/modelo2"])
        
        # Solo se llamaron modelos locales de config
        assert llamadas_nvidia == []  # nvidia_chat NUNCA llamado
        assert len(llamadas_ollama) == 1  # solo qwen2.5-coder:7b de config
        assert llamadas_ollama[0] == "qwen2.5-coder:7b"
        
        assert len(resultado["respuestas"]) == 1
        assert resultado["respuestas"][0]["modelo"] == "qwen2.5-coder:7b"
        assert not resultado["respuestas"][0]["error"]
    
    def test_opencode_solo_local_lanza_error_privacidad(self, tmp_path, monkeypatch):
        """Con NEUTRON_CLIENTE=opencode y un proyecto solo_local: ErrorPrivacidad."""
        # Mock solo la privacidad a nivel de módulo: exigir_para_cliente real la usa para decidir.
        # (igual que test_desde_opencode_no_sale_nada_solo_local en test_relevo_opencode.py)
        monkeypatch.setattr(privacidad, "privacidad", lambda proyecto="", ruta="": ("secreto", "solo_local"))
        monkeypatch.setenv("NEUTRON_CLIENTE", "opencode")
        
        # Mock ollama_chat por si acaso, pero no debería llamarse
        monkeypatch.setattr(consejo, "ollama_chat", lambda *a, **k: "ok")
        monkeypatch.setattr(consejo, "BANDEJA", tmp_path / "bandeja")
        monkeypatch.setattr(registro, "DATOS", tmp_path)
        monkeypatch.setattr(consejo, "RAIZ", tmp_path)
        monkeypatch.setitem(consejo.CONFIG["consejo"], "max_palabras", 250)
        
        with pytest.raises(privacidad.ErrorPrivacidad) as exc:
            consejo.consultar("Pregunta test", "secreto")
        
        assert "solo_local" in str(exc.value)
        assert "no puede ir a la nube" in str(exc.value) or "no puede salir" in str(exc.value)