"""App de escritorio de prueba para el nivel 2 de las pruebas de flujo (GTK 3: expone accesibilidad por AT-SPI).

Un formulario: Nombre, Sede (lista) y Guardar; al guardar con los dos datos dice «Guardado» y suma el cliente a la
lista. La misma lógica que el formulario web del nivel 1, para comparar los dos niveles con el mismo objetivo.
Se corre DENTRO de la distro de pruebas: python3 app.py (perfil «probar_linux»).
"""

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk  # noqa: E402


class Ventana(Gtk.Window):
    def __init__(self):
        super().__init__(title="Clientes")
        self.set_default_size(420, 300)
        caja = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin=12)
        self.add(caja)
        fila = Gtk.Box(spacing=6)
        etiqueta = Gtk.Label(label="Nombre")
        self.nombre = Gtk.Entry()
        self.nombre.get_accessible().set_name("Nombre")
        etiqueta.set_mnemonic_widget(self.nombre)
        fila.pack_start(etiqueta, False, False, 0)
        fila.pack_start(self.nombre, True, True, 0)
        caja.pack_start(fila, False, False, 0)
        fila = Gtk.Box(spacing=6)
        fila.pack_start(Gtk.Label(label="Sede"), False, False, 0)
        self.sede = Gtk.ComboBoxText()
        for opcion in ("Norte", "Sur"):
            self.sede.append_text(opcion)
        self.sede.get_accessible().set_name("Sede")
        fila.pack_start(self.sede, True, True, 0)
        caja.pack_start(fila, False, False, 0)
        guardar = Gtk.Button(label="Guardar")
        guardar.connect("clicked", self.guardar)
        caja.pack_start(guardar, False, False, 0)
        self.aviso = Gtk.Label(label="")
        caja.pack_start(self.aviso, False, False, 0)
        self.lista = Gtk.ListBox()
        caja.pack_start(self.lista, True, True, 0)

    def guardar(self, _boton):
        nombre, sede = self.nombre.get_text().strip(), self.sede.get_active_text()
        if not nombre or not sede:
            self.aviso.set_text("Falta el nombre o la sede")
            return
        self.lista.add(Gtk.Label(label=f"{nombre} ({sede})"))
        self.lista.show_all()
        self.aviso.set_text("Guardado")


ventana = Ventana()
ventana.connect("destroy", Gtk.main_quit)
ventana.show_all()
Gtk.main()
