; =============================================================
;  NEUTRON - instalador para Windows (Inno Setup 6), como las apps de escritorio
;
;  Lo compila scripts\instalador.ps1 (que antes arma dist\Neutron con construir_app.ps1 -Repartir):
;    ISCC.exe /DVersion=2026.11.07 scripts\neutron.iss
;  Resultado: dist\entregas\NeutronSetup-<version>.exe
;
;  el dueño, 2026-11-07: «un .exe de verdad»; sin pedir administrador y con la carpeta a elección. El
;  paquete no lleva nada personal: las llaves, las memorias, el tablero y el historial llegan de
;  OneDrive (puente\nube.py) la primera vez que se abre.
; =============================================================

#ifndef Version
  #define Version "0.0.0"
#endif

[Setup]
; El AppId dice «este es el mismo Neutron»: instalar otra versión actualiza la que hay. NO cambiarlo nunca.
AppId={{A3E1C7B2-5D44-4F0E-9B61-7C2D8E3F4A10}
AppName=Neutron
AppVersion={#Version}
AppVerName=Neutron {#Version}
AppPublisher=Neutron
DefaultDirName={code:CarpetaPorDefecto}
DefaultGroupName=Neutron
; Como otras apps: para este usuario, sin administrador. La carpeta se elige (y se recuerda al actualizar).
PrivilegesRequired=lowest
DisableDirPage=no
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
OutputDir=..\dist\entregas
OutputBaseFilename=NeutronSetup-{#Version}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\puente\panel\neutron.ico
UninstallDisplayIcon={app}\Neutron.exe
UninstallDisplayName=Neutron
CloseApplications=yes

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "escritorio"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"

[InstallDelete]
; Las librerías de la versión anterior pueden sobrar en la nueva: la base del programa se rehace entera.
Type: filesandordirs; Name: "{app}\_neutron"

[Files]
Source: "..\dist\Neutron\Neutron.exe";     DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Neutron\neutron-mcp.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Neutron\_neutron\*";      DestDir: "{app}\_neutron"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\Neutron\config\*";        DestDir: "{app}\config"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\Neutron\opencode\*";      DestDir: "{app}\opencode"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\Neutron\plantillas\*";    DestDir: "{app}\plantillas"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\dist\Neutron\skill\*";         DestDir: "{app}\skill"; Flags: ignoreversion recursesubdirs createallsubdirs
; Herramientas que viajan dentro del instalador (2026-11-17): HVE para el video local. Colibri no (unos 20 GB).
Source: "..\dist\Neutron\herramientas\*";  DestDir: "{app}\herramientas"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist
Source: "..\dist\Neutron\.env.ejemplo";    DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\dist\Neutron\LICENSE";         DestDir: "{app}"; Flags: ignoreversion
Source: "..\docs\Guia de Neutron.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\dist\Neutron\VERSION.txt";     DestDir: "{app}"; Flags: ignoreversion
; Los proyectos del dueño llegan de OneDrive: el de ejemplo solo si no hay ninguno, y nunca se borra.
Source: "..\dist\Neutron\proyectos.yaml";  DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall

[Dirs]
; Lo de cada equipo: no se borra al desinstalar ni al actualizar.
Name: "{app}\datos";     Flags: uninsneveruninstall
Name: "{app}\contexto";  Flags: uninsneveruninstall
Name: "{app}\bandeja";   Flags: uninsneveruninstall
Name: "{app}\worktrees"; Flags: uninsneveruninstall

[Icons]
Name: "{autoprograms}\Neutron"; Filename: "{app}\Neutron.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\Guía de Neutron"; Filename: "{app}\Guia de Neutron.html"
Name: "{autodesktop}\Neutron";  Filename: "{app}\Neutron.exe"; WorkingDir: "{app}"; Tasks: escritorio

[Run]
Filename: "{app}\Neutron.exe"; Description: "Abrir Neutron"; Flags: postinstall skipifsilent nowait

[Code]
{ Fuera de C: si hay un E: (el dueño: «C es el Windows; si se llena me quedo sin moverme»); si no, la de usuario. }
function CarpetaPorDefecto(Param: String): String;
begin
  if DirExists('E:\') then
    Result := 'E:\Neutron'
  else
    Result := ExpandConstant('{localappdata}\Programs\Neutron');
end;
