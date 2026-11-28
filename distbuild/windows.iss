#ifndef BundleDir
  #error BundleDir required
#endif
#ifndef OutputDir
  #error OutputDir required
#endif
#ifndef OutputName
  #error OutputName required
#endif
[Setup]
AppId=Somniel.Confluence.Preview
AppName=Confluence Preview
AppVersion=0.1.0-alpha
DefaultDirName={localappdata}\Programs\Confluence Preview
DefaultGroupName=Confluence Preview
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
Compression=lzma2
SolidCompression=yes
UninstallDisplayIcon={app}\Confluence.exe
DisableProgramGroupPage=yes
[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{group}\Confluence Preview"; Filename: "{app}\Confluence.exe"
[Run]
Filename: "{app}\Confluence.exe"; Description: "Launch Confluence Preview"; Flags: nowait postinstall skipifsilent unchecked
