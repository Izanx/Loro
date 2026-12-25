# Loro installer for Windows (PowerShell 5.1 or newer).
#
#   irm <address>/install.ps1 | iex
#   $env:LORO_ARGS = '--yes --no-autostart'; irm <address>/install.ps1 | iex
#   powershell -ExecutionPolicy Bypass -File install.ps1 --yes
#
# It needs Python 3.11 or newer and nothing else: it makes an isolated environment, installs Loro in it and hands
# over to `loro setup`, which asks what you want and starts the server. Run it again to update.
# The options are the ones of install.sh: --yes --no-autostart --keep-awake --no-open --no-start --source --python
# --home --uninstall --purge --help. This file is plain ASCII on purpose (accents are \u escapes), so that Windows
# PowerShell reads it the same from a file and from `irm | iex`.

# Where Loro comes from (a pip requirement: a package name, a git URL or a folder). Set it when publishing.
$DefaultSource = 'https://github.com/Izanx/Loro/archive/refs/heads/main.zip'

function Install-Loro {
    param([string[]]$Arguments)

    $ErrorActionPreference = 'Continue'
    $ProgressPreference = 'SilentlyContinue'

    $assumeYes = $false; $uninstall = $false; $purge = $false; $showHelp = $false
    $source = $env:LORO_SOURCE; $pythonPath = $env:LORO_PYTHON
    $loroHome = $env:LORO_HOME
    if (-not $loroHome) { $loroHome = Join-Path $env:LOCALAPPDATA 'Loro' }
    $setupArgs = New-Object System.Collections.Generic.List[string]
    $setupArgs.Add('--no-logo')  # this script already drew the parrot

    # ------------------------------------------------------------ texts (Spanish when Windows is in Spanish)
    $langName = ''
    if ($env:LORO_LANG) { $langName = $env:LORO_LANG } else { $langName = (Get-UICulture).Name }
    $spanish = $langName.ToLower().StartsWith('es')
    # T 'English {0}' 'Espa\u00f1ol {0}' value: only the Spanish template is unescaped, so a path in a value keeps its backslashes.
    function T([string]$en, [string]$es, [object[]]$values = @()) {
        $text = $en
        if ($spanish) { $text = [regex]::Unescape($es) }
        if ($values.Count -gt 0) { return [string]::Format($text, $values) }
        return $text
    }

    # ------------------------------------------------------------ looks
    $esc = [string][char]27
    $useAnsi = [bool]($env:WT_SESSION -or $env:TERM_PROGRAM -or $PSVersionTable.PSVersion.Major -ge 7)
    if ($env:NO_COLOR -or [Console]::IsOutputRedirected) { $useAnsi = $false }
    $logoLines = @'
# LOGO-BEGIN
{E}[0m                       {E}[38;2;192;96;72;48;2;216;96;72m{T}{E}[0;38;2;240;48;48m{B}{E}[0m{E}[0m
{E}[0m                     {E}[0;38;2;24;192;96m{B}{E}[38;2;96;144;72;48;2;192;96;72m{T}{E}[38;2;255;72;48;48;2;240;48;48m{T}{E}[38;2;240;48;48;48;2;240;72;48m{T}{E}[0m{E}[0m
{E}[0m                  {E}[0;38;2;48;192;96m{B}{E}[0;38;2;24;192;96m{B}{E}[0;38;2;48;168;96m{B}{E}[38;2;120;144;72;48;2;216;96;72m{T}{E}[38;2;255;48;48;48;2;240;48;48m{T}{E}[38;2;240;72;48;48;2;240;72;48m{T}{E}[38;2;255;72;48;48;2;240;48;48m{T}{E}[0m   {E}[0;38;2;24;192;216m{B}{E}[0;38;2;24;168;216m{B}{E}[0m{E}[0m
{E}[0m              {E}[0;38;2;24;192;96m{B}{E}[0m {E}[0;38;2;24;168;96m{B}{E}[38;2;24;168;96;48;2;48;192;96m{T}{E}[38;2;48;192;96;48;2;24;192;96m{T}{E}[38;2;24;192;96;48;2;48;168;96m{T}{E}[38;2;144;120;72;48;2;216;72;48m{T}{E}[38;2;255;48;48;48;2;240;48;48m{T}{E}[38;2;240;72;48;48;2;255;72;72m{T}{E}[38;2;240;72;48;48;2;255;48;48m{T}{E}[0m {E}[0;38;2;24;192;216m{B}{E}[38;2;24;168;216;48;2;24;192;216m{T}{T}{E}[38;2;24;192;240;48;2;24;192;216m{T}{E}[0;38;2;24;168;216m{T}{E}[0m{E}[0m
{E}[0m              {E}[38;2;24;192;96;48;2;48;192;96m{T}{E}[38;2;24;168;96;48;2;24;192;96m{T}{E}[38;2;24;192;96;48;2;24;192;96m{T}{E}[38;2;48;192;96;48;2;24;192;96m{T}{E}[38;2;24;192;96;48;2;48;168;96m{T}{E}[38;2;144;120;72;48;2;216;72;48m{T}{E}[38;2;255;48;48;48;2;255;48;48m{T}{E}[38;2;240;72;48;48;2;240;48;48m{T}{E}[38;2;255;48;48;48;2;48;168;192m{T}{E}[38;2;24;168;216;48;2;24;192;216m{T}{E}[38;2;24;192;216;48;2;48;192;216m{T}{E}[38;2;24;192;216;48;2;24;192;216m{T}{E}[38;2;24;168;216;48;2;0;168;216m{T}{E}[0;38;2;48;192;216m{T}{E}[0;38;2;48;168;192m{T}{E}[0m{E}[0m
{E}[0m             {E}[0;38;2;144;216;168m{B}{E}[38;2;48;192;96;48;2;24;192;96m{T}{E}[38;2;24;168;96;48;2;24;168;96m{T}{E}[38;2;48;168;96;48;2;24;168;96m{T}{E}[38;2;24;192;96;48;2;24;192;96m{T}{E}[38;2;120;144;72;48;2;192;72;48m{T}{E}[38;2;255;48;48;48;2;255;72;72m{T}{E}[38;2;240;48;48;48;2;72;168;192m{T}{E}[38;2;48;168;192;48;2;0;192;216m{T}{E}[38;2;24;192;240;48;2;48;168;192m{T}{E}[38;2;24;168;216;48;2;144;192;120m{T}{E}[38;2;24;168;216;48;2;255;192;24m{T}{E}[38;2;72;192;192;48;2;255;192;24m{T}{E}[0;38;2;255;192;24m{B}{E}[0;38;2;255;216;48m{B}{E}[38;2;240;192;48;48;2;255;216;48m{T}{E}[0;38;2;255;216;48m{B}{E}[0;38;2;240;192;24m{B}{E}[0m{E}[0m
{E}[0m         {E}[0;38;2;255;255;255m{B}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[38;2;240;255;255;48;2;255;255;255m{T}{E}[38;2;48;192;96;48;2;144;216;168m{T}{E}[38;2;24;168;96;48;2;24;168;72m{T}{E}[38;2;24;192;96;48;2;24;192;96m{T}{E}[38;2;72;168;96;48;2;144;120;72m{T}{E}[38;2;255;72;48;48;2;168;120;144m{T}{E}[38;2;120;168;192;48;2;48;192;240m{T}{E}[38;2;24;192;216;48;2;216;240;240m{T}{E}[38;2;168;216;240;48;2;255;255;255m{T}{E}[38;2;240;216;96;48;2;255;255;255m{T}{E}[38;2;255;192;24;48;2;240;240;240m{T}{E}[38;2;255;192;24;48;2;240;240;192m{T}{E}[38;2;240;192;24;48;2;255;216;144m{T}{E}[0;38;2;255;216;48m{T}{E}[0;38;2;240;192;48m{T}{E}[0;38;2;255;192;48m{T}{E}[0;38;2;240;192;48m{T}{E}[0m{E}[0m
{E}[0m      {E}[0;38;2;255;255;255m{B}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{T}{T}{E}[38;2;240;240;240;48;2;255;255;255m{T}{E}[38;2;72;192;120;48;2;216;240;240m{T}{E}[38;2;24;168;72;48;2;72;168;96m{T}{E}[38;2;144;120;96;48;2;168;192;192m{T}{E}[38;2;120;192;240;48;2;240;255;255m{T}{E}[38;2;240;240;255;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;240;255;255m{T}{E}[38;2;240;255;255;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;255;255;255;48;2;255;255;240m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[0;38;2;255;255;240m{B}{E}[0m{E}[0m
{E}[0m     {E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;255;255;255;48;2;240;240;240m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{E}[38;2;240;255;255;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;240;240;48;2;255;255;255m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;255;255;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{E}[38;2;255;255;255;48;2;240;240;240m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[0m{E}[0m
{E}[0m    {E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[38;2;255;255;255;48;2;192;192;192m{T}{E}[38;2;255;255;255;48;2;96;120;120m{T}{E}[38;2;255;255;255;48;2;72;96;96m{T}{E}[38;2;255;255;255;48;2;72;72;72m{T}{E}[38;2;240;240;240;48;2;48;72;72m{T}{E}[38;2;240;240;240;48;2;48;48;72m{T}{E}[38;2;240;240;240;48;2;48;48;48m{T}{T}{E}[38;2;240;240;240;48;2;24;48;48m{T}{T}{T}{T}{E}[38;2;240;240;240;48;2;48;48;48m{T}{T}{E}[38;2;240;240;240;48;2;48;48;72m{T}{E}[38;2;240;240;240;48;2;48;72;72m{T}{E}[38;2;255;255;255;48;2;72;72;72m{T}{E}[38;2;255;255;255;48;2;72;96;96m{T}{E}[38;2;255;255;255;48;2;96;120;120m{T}{E}[38;2;255;255;255;48;2;192;192;192m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[0m{E}[0m
{E}[0m {E}[0;38;2;240;240;240m{B}{E}[0;38;2;192;216;216m{B}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;240;240;240m{T}{E}[38;2;168;168;168;48;2;48;72;72m{T}{E}[38;2;0;24;24;48;2;24;24;24m{T}{E}[38;2;0;24;24;48;2;24;48;48m{T}{E}[38;2;24;24;24;48;2;24;24;48m{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{T}{T}{T}{T}{T}{T}{T}{T}{T}{T}{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;24;24;24;48;2;24;24;48m{T}{E}[38;2;0;24;24;48;2;24;48;48m{T}{E}[38;2;0;24;24;48;2;0;24;24m{T}{E}[38;2;192;192;192;48;2;72;96;96m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[0;38;2;192;216;216m{B}{E}[0;38;2;240;240;240m{B}{E}[0m{E}[0m
{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;216;216;216;48;2;216;240;240m{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;48;48;72;48;2;48;48;72m{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;24;48;48;48;2;48;120;144m{T}{E}[38;2;48;120;144;48;2;72;255;255m{T}{E}[38;2;24;72;72;48;2;48;144;168m{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{T}{E}[38;2;24;24;48;48;2;0;24;48m{T}{T}{T}{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;24;72;72;48;2;48;144;168m{T}{E}[38;2;48;120;144;48;2;72;255;255m{T}{E}[38;2;24;48;48;48;2;48;120;144m{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;24;24;24;48;2;24;24;48m{T}{E}[38;2;72;72;72;48;2;72;72;72m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;216;216;216;48;2;216;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[0m
{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;48;48;72;48;2;48;48;72m{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{E}[38;2;24;24;24;48;2;24;24;24m{T}{E}[38;2;48;120;144;48;2;48;120;144m{T}{E}[38;2;72;240;240;48;2;72;240;240m{T}{E}[38;2;48;144;168;48;2;48;168;168m{T}{E}[38;2;24;24;24;48;2;24;24;24m{T}{E}[38;2;24;24;48;48;2;24;48;48m{T}{E}[38;2;24;24;48;48;2;192;144;48m{T}{E}[38;2;96;96;48;48;2;255;192;24m{T}{E}[38;2;144;120;48;48;2;255;216;72m{T}{T}{E}[38;2;96;96;48;48;2;255;192;24m{T}{E}[38;2;24;24;48;48;2;192;144;48m{T}{E}[38;2;24;24;48;48;2;24;48;48m{T}{E}[38;2;24;24;24;48;2;24;24;24m{T}{E}[38;2;48;144;168;48;2;48;168;168m{T}{E}[38;2;72;240;240;48;2;72;240;240m{T}{E}[38;2;48;120;144;48;2;48;120;144m{T}{E}[38;2;24;24;24;48;2;24;24;24m{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{E}[38;2;72;72;72;48;2;72;72;72m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[0m
{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;216;240;240m{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;48;48;72;48;2;48;48;72m{T}{E}[38;2;24;24;48;48;2;24;24;48m{T}{E}[38;2;24;24;24;48;2;24;24;48m{T}{E}[38;2;48;96;120;48;2;24;48;48m{T}{E}[38;2;72;255;255;48;2;48;120;120m{T}{E}[38;2;48;144;168;48;2;24;48;72m{T}{E}[38;2;0;0;24;48;2;48;48;48m{T}{E}[38;2;144;120;48;48;2;240;192;48m{T}{E}[38;2;255;192;24;48;2;240;192;24m{T}{E}[38;2;240;168;24;48;2;240;192;24m{T}{E}[38;2;240;216;72;48;2;240;216;72m{T}{T}{E}[38;2;240;168;24;48;2;240;192;24m{T}{E}[38;2;255;192;24;48;2;240;192;24m{T}{E}[38;2;144;120;48;48;2;240;168;48m{T}{E}[38;2;0;0;24;48;2;24;24;48m{T}{E}[38;2;48;144;168;48;2;24;48;72m{T}{E}[38;2;72;255;255;48;2;48;120;120m{T}{E}[38;2;48;96;120;48;2;24;48;48m{T}{E}[38;2;24;24;24;48;2;24;24;48m{T}{E}[38;2;24;24;48;48;2;24;24;24m{T}{E}[38;2;72;72;72;48;2;72;72;72m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;240;240;240;48;2;216;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[0m
{E}[0;38;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;240;240;240m{T}{E}[38;2;216;216;216;48;2;192;216;216m{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;72;96;96;48;2;216;216;216m{T}{E}[38;2;0;24;24;48;2;48;48;48m{T}{E}[38;2;24;48;48;48;2;0;24;24m{T}{E}[38;2;24;24;48;48;2;0;24;24m{T}{E}[38;2;24;24;24;48;2;0;24;24m{T}{E}[38;2;24;24;48;48;2;0;0;24m{T}{E}[38;2;72;72;48;48;2;72;72;48m{T}{E}[38;2;255;192;24;48;2;255;192;48m{T}{E}[38;2;240;192;48;48;2;240;192;48m{T}{E}[38;2;240;192;24;48;2;240;192;24m{T}{E}[38;2;240;216;72;48;2;240;216;72m{T}{T}{E}[38;2;240;192;24;48;2;240;192;24m{T}{E}[38;2;240;192;48;48;2;240;192;48m{T}{E}[38;2;255;192;24;48;2;255;192;48m{T}{E}[38;2;72;72;48;48;2;72;72;48m{T}{E}[38;2;24;24;48;48;2;0;0;24m{T}{E}[38;2;24;24;24;48;2;0;24;24m{T}{E}[38;2;24;24;48;48;2;0;24;24m{T}{E}[38;2;24;48;48;48;2;0;24;24m{T}{E}[38;2;0;0;24;48;2;48;48;72m{T}{E}[38;2;96;96;120;48;2;216;216;216m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{E}[38;2;240;240;240;48;2;240;240;240m{T}{E}[38;2;216;216;216;48;2;192;216;216m{T}{E}[38;2;255;255;255;48;2;240;240;240m{T}{E}[0;38;2;255;255;255m{T}{E}[0m
{E}[0m   {E}[0;38;2;240;240;240m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[38;2;240;240;240;48;2;255;255;255m{T}{E}[38;2;168;168;168;48;2;255;255;255m{T}{E}[38;2;144;144;144;48;2;255;255;255m{T}{T}{E}[38;2;144;144;168;48;2;255;255;255m{T}{E}[38;2;216;216;192;48;2;255;255;240m{T}{E}[38;2;240;192;24;48;2;240;168;48m{T}{E}[38;2;240;192;48;48;2;240;168;24m{T}{E}[38;2;240;192;24;48;2;240;192;48m{T}{E}[38;2;240;192;48;48;2;240;192;24m{T}{T}{E}[38;2;240;192;24;48;2;240;192;48m{T}{E}[38;2;240;192;48;48;2;240;168;24m{T}{E}[38;2;240;192;24;48;2;240;168;48m{T}{E}[38;2;216;216;192;48;2;255;255;240m{T}{E}[38;2;144;144;168;48;2;255;255;255m{T}{E}[38;2;144;144;144;48;2;255;255;255m{T}{T}{E}[38;2;168;168;168;48;2;255;255;255m{T}{E}[38;2;240;240;240;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[0;38;2;240;240;240m{T}{E}[0m{E}[0m
{E}[0m    {E}[0;38;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[38;2;240;240;240;48;2;255;255;255m{T}{T}{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;192;96;48;2;255;240;216m{T}{E}[38;2;240;144;0;48;2;240;168;24m{T}{E}[38;2;240;168;24;48;2;240;144;24m{T}{E}[38;2;240;192;48;48;2;240;168;24m{T}{T}{E}[38;2;240;168;24;48;2;240;144;24m{T}{E}[38;2;240;144;0;48;2;240;168;24m{T}{E}[38;2;240;192;96;48;2;255;240;216m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{E}[38;2;240;240;240;48;2;255;255;255m{T}{T}{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{E}[0;38;2;255;255;255m{T}{E}[0m{E}[0m
{E}[0m      {E}[0;38;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{T}{T}{E}[38;2;240;240;192;48;2;255;255;255m{T}{E}[38;2;240;168;48;48;2;255;240;240m{T}{E}[38;2;240;144;24;48;2;240;240;192m{T}{T}{E}[38;2;240;168;48;48;2;255;240;240m{T}{E}[38;2;240;240;192;48;2;255;255;255m{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{T}{T}{E}[0;38;2;255;255;255m{T}{E}[0m{E}[0m
{E}[0m         {E}[0;38;2;255;255;255m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{E}[38;2;255;255;255;48;2;255;255;240m{T}{T}{E}[38;2;255;255;255;48;2;255;255;255m{T}{T}{T}{T}{T}{E}[0;38;2;255;255;255m{T}{T}{E}[0m{E}[0m
# LOGO-END
'@
    function Show-Logo {
        if (-not $useAnsi) { return }
        foreach ($line in ($logoLines -split "`r?`n")) {
            if ($line.StartsWith('# LOGO-') -or $line.Length -eq 0) { continue }
            $line = $line.Replace('{E}', $esc).Replace('{T}', [string][char]0x2580).Replace('{B}', [string][char]0x2584)
            Write-Host $line
        }
        Write-Host ''
    }
    function Write-Ok([string]$text)   { Write-Host '  ' -NoNewline; Write-Host ([string][char]0x221A) -NoNewline -ForegroundColor Green; Write-Host " $text" }
    function Write-Warn([string]$text) { Write-Host '  ' -NoNewline; Write-Host '!' -NoNewline -ForegroundColor Yellow; Write-Host " $text" }
    function Write-Fail([string]$text) { Write-Host '  ' -NoNewline; Write-Host 'x' -NoNewline -ForegroundColor Red; Write-Host " $text" }
    function Stop-Install([string]$text) { Write-Fail $text; throw [System.OperationCanceledException]::new($text) }

    function Show-Usage {
        Write-Host (T 'Loro installer (Windows)' 'Instalador de Loro (Windows)')
        Write-Host ''
        Write-Host (T 'Options:' 'Opciones:')
        Write-Host ('  -y, --yes         ' + (T 'do not ask anything: use the defaults' 'no preguntar nada: usar lo recomendado'))
        Write-Host ('  --no-autostart    ' + (T 'do not start Loro when you log in' 'no abrir Loro al iniciar sesi\u00f3n'))
        Write-Host ('  --keep-awake      ' + (T 'keep the computer awake while Loro runs' 'mantener el ordenador despierto mientras Loro funciona'))
        Write-Host ('  --no-open         ' + (T 'do not open the welcome page' 'no abrir la p\u00e1gina de bienvenida'))
        Write-Host ('  --no-start        ' + (T 'install, but do not start the server' 'instalar, pero no arrancar el servidor'))
        Write-Host ('  --source SPEC     ' + (T 'where Loro comes from (package, git URL or folder)' 'de d\u00f3nde sale Loro (paquete, URL de git o carpeta)'))
        Write-Host ('  --python PATH     ' + (T 'Python to use (3.11 or newer)' 'Python que usar (3.11 o m\u00e1s reciente)'))
        Write-Host ('  --home DIR        ' + (T 'install folder (default %LOCALAPPDATA%\Loro)' 'carpeta de instalaci\u00f3n (por defecto %LOCALAPPDATA%\\Loro)'))
        Write-Host ('  --uninstall       ' + (T 'remove Loro (your data stays)' 'quitar Loro (tus datos se quedan)'))
        Write-Host ('  --purge           ' + (T 'with --uninstall, also delete your data' 'con --uninstall, borrar tambi\u00e9n tus datos'))
        Write-Host ('  -h, --help        ' + (T 'this help' 'esta ayuda'))
    }

    # ------------------------------------------------------------ arguments
    $all = New-Object System.Collections.Generic.List[string]
    foreach ($a in $Arguments) { if ($a) { $all.Add($a) } }
    if ($env:LORO_ARGS) { foreach ($a in ($env:LORO_ARGS -split '\s+')) { if ($a) { $all.Add($a) } } }
    for ($i = 0; $i -lt $all.Count; $i++) {
        switch ($all[$i]) {
            { $_ -in '-y', '--yes', '-Yes' } { $assumeYes = $true; $setupArgs.Add('--yes') }
            '--no-autostart' { $setupArgs.Add('--no-autostart') }
            '--keep-awake' { $setupArgs.Add('--keep-awake') }
            '--no-open' { $setupArgs.Add('--no-open-browser') }
            '--no-start' { $setupArgs.Add('--no-start') }
            '--source' { $i++; $source = $all[$i] }
            '--python' { $i++; $pythonPath = $all[$i] }
            '--home' { $i++; $loroHome = $all[$i] }
            '--uninstall' { $uninstall = $true }
            '--purge' { $purge = $true }
            { $_ -in '-h', '--help' } { $showHelp = $true }
            default { Show-Usage; Stop-Install (T 'Unknown option: {0}' 'Opci\u00f3n desconocida: {0}' @($all[$i])) }
        }
    }
    if ($showHelp) { Show-Usage; return }

    # A relative folder would leave a command that only works from this one.
    $loroHome = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($loroHome)
    $venv = Join-Path $loroHome 'venv'
    $scripts = Join-Path $venv 'Scripts'
    $venvPython = Join-Path $scripts 'python.exe'
    $loroExe = Join-Path $scripts 'loro.exe'
    $binDir = Join-Path $loroHome 'bin'  # only `loro.cmd` goes on the PATH, not python.exe and pip.exe of the environment

    function Remove-FromUserPath([string]$dir) {
        $current = [Environment]::GetEnvironmentVariable('Path', 'User')
        if (-not $current) { return }
        $kept = @($current -split ';' | Where-Object { $_ -and ($_.TrimEnd('\') -ne $dir.TrimEnd('\')) })
        [Environment]::SetEnvironmentVariable('Path', ($kept -join ';'), 'User')
    }

    Show-Logo
    Write-Host '  ' -NoNewline; Write-Host 'Loro' -NoNewline -ForegroundColor Cyan; Write-Host (' ' + (T 'installer' 'instalador'))
    Write-Host ''

    # ------------------------------------------------------------ uninstall
    if ($uninstall) {
        Write-Host (T 'Removing Loro' 'Quitando Loro')
        $dataDir = ''
        if (Test-Path $venvPython) {
            $dataDir = (& $venvPython -c 'from loro_api.config import get_default_data_dir; print(get_default_data_dir())' 2>$null)
            & $loroExe --uninstall-autostart *> $null
            $global:LASTEXITCODE = 0  # a failed clean-up of the autostart must not make the whole removal look failed
            Write-Ok (T 'Start at login removed' 'Arranque al iniciar sesi\u00f3n quitado')
        }
        Remove-FromUserPath $scripts
        Remove-FromUserPath $binDir
        if ((Test-Path $venv) -and $venv.EndsWith('venv')) {
            # The server is usually running: Windows will not delete python.exe while it is in use.
            Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.Path.StartsWith($venv, [System.StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force -ErrorAction SilentlyContinue
            Start-Sleep -Seconds 1
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $venv
            if (Test-Path $venv) { Write-Fail ((T 'Could not remove all of it (something is still using it). Close Loro and run this again.' 'No he podido quitarlo del todo (algo lo est\u00e1 usando). Cierra Loro y vuelve a ejecutar esto.') + ": $venv") }
            else { Write-Ok ((T 'Program removed' 'Programa quitado') + ": $venv") }
        }
        if (Test-Path $binDir) { Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $binDir }
        if ((Test-Path $loroHome) -and -not (Get-ChildItem $loroHome -Force)) { Remove-Item $loroHome }
        # Deleting a folder needs proof that it is Loro's: its settings or database, and never a project or the home folder.
        $isLoroData = $false
        if ($dataDir -and (Test-Path -LiteralPath $dataDir)) {
            $config = Join-Path $dataDir 'config.json'
            $isLoroData = (-not (Test-Path -LiteralPath (Join-Path $dataDir '.git'))) -and
                ($dataDir.TrimEnd('\') -ne $HOME.TrimEnd('\')) -and
                ((Test-Path -LiteralPath (Join-Path $dataDir 'knowledge.sqlite3')) -or (Test-Path -LiteralPath (Join-Path $dataDir '.loro.lock')) -or
                 ((Test-Path -LiteralPath $config) -and (Select-String -LiteralPath $config -SimpleMatch '"api_token"' -Quiet)))
        }
        if ($purge -and $dataDir -and (Test-Path $dataDir) -and -not $isLoroData) {
            Write-Host ('  ' + (T '{0} does not look like Loro''s own data folder. Nothing was deleted: remove it yourself if it is.' '{0} no parece la carpeta de datos de Loro. No se ha borrado nada: b\u00f3rrala t\u00fa si lo es.' @($dataDir)))
        }
        elseif ($purge -and $dataDir -and (Test-Path $dataDir)) {
            $answer = 'y'
            if (-not $assumeYes) { $answer = Read-Host (T 'Delete ALL your Loro data in {0}? Type yes' '\u00bfBorrar TODOS tus datos de Loro en {0}? Escribe s\u00ed' @($dataDir)) }
            if ($answer -match '^(y|yes|s|si|s\u00ed)$') { Remove-Item -Recurse -Force $dataDir; Write-Ok (T 'Data deleted' 'Datos borrados') }
            else { Write-Host ('  ' + (T 'Data kept' 'Datos conservados')) }
        }
        elseif ($dataDir) {
            Write-Host ('  ' + (T 'Your data stays in {0} (use --purge to delete it).' 'Tus datos siguen en {0} (usa --purge para borrarlos).' @($dataDir)))
        }
        Write-Host ('  ' + (T 'If Loro is still open, quit it from its tray icon.' 'Si Loro sigue abierto, ci\u00e9rralo desde su icono de la bandeja.'))
        return
    }

    # ------------------------------------------------------------ system and Python
    $arch = $env:PROCESSOR_ARCHITECTURE
    Write-Ok ('Windows ' + [Environment]::OSVersion.Version.ToString() + " $arch")

    function Test-Python([string]$exe, [string[]]$prefix) {
        try {
            $out = & $exe @prefix -c "import sys; print(sys.executable); sys.exit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $out) { return [string]($out | Select-Object -Last 1) }
        } catch { }
        return $null
    }
    function Find-Python {
        # A Python installed a minute ago (winget, python.org) is not on the PATH of this window yet: read the PATH again from Windows.
        $freshPath = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
        foreach ($dir in ($freshPath -split ';')) {
            if ($dir -and -not (($env:Path -split ';') -contains $dir)) { $env:Path = $env:Path + ';' + $dir }
        }
        foreach ($candidate in @(@('py', '-3.13'), @('py', '-3.12'), @('py', '-3.11'), @('python'), @('python3'))) {
            if (-not (Get-Command $candidate[0] -ErrorAction SilentlyContinue)) { continue }
            $prefix = @(); if ($candidate.Count -gt 1) { $prefix = @($candidate[1]) }
            $found = Test-Python $candidate[0] $prefix
            if ($found) { return $found }
        }
        # Still nothing: look in the places where the Windows installers put Python, whatever the PATH says.
        $roots = @((Join-Path $env:LOCALAPPDATA 'Programs\Python'), $env:ProgramFiles, ${env:ProgramFiles(x86)}, 'C:\')
        foreach ($root in $roots) {
            if (-not $root -or -not (Test-Path $root)) { continue }
            $folders = Get-ChildItem -Path $root -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue | Sort-Object Name -Descending
            foreach ($folder in $folders) {
                $exe = Join-Path $folder.FullName 'python.exe'
                if (Test-Path $exe) { $found = Test-Python $exe @(); if ($found) { return $found } }
            }
        }
        return $null
    }
    $python = $null
    if ($pythonPath) { $python = Test-Python $pythonPath @() } else { $python = Find-Python }
    if (-not $python -and -not $pythonPath -and (Get-Command winget -ErrorAction SilentlyContinue)) {
        # Windows 10 and 11 bring winget: offer to install Python so nobody has to copy a command, close the window and start again.
        # Asked only with a person at the keyboard, or with --yes; a script without --yes keeps the old message below.
        $answer = 'n'
        if ($assumeYes) { $answer = 'y' }
        elseif ([Environment]::UserInteractive -and -not [Console]::IsInputRedirected) {
            $answer = Read-Host ((T 'Python 3.11 or newer was not found. Install Python 3.12 now with winget? (Y/n)' 'No se ha encontrado Python 3.11 o m\u00e1s reciente. \u00bfInstalo Python 3.12 ahora con winget? (S/n)'))
            $answer = ([string]$answer).Trim()
            if ($answer -eq '') { $answer = 'y' }
        }
        if ($answer -match '^(y|yes|s|si|s\u00ed)$') {
            Write-Host ('  ' + (T 'Installing Python 3.12 with winget (about a minute)...' 'Instalando Python 3.12 con winget (cerca de un minuto)...'))
            $wingetLog = Join-Path ([IO.Path]::GetTempPath()) 'loro-winget-python.log'
            $installer = Start-Process -FilePath 'winget' -ArgumentList 'install -e --id Python.Python.3.12 --silent --accept-package-agreements --accept-source-agreements' -NoNewWindow -Wait -PassThru -RedirectStandardOutput $wingetLog -RedirectStandardError ($wingetLog + '.err')
            if ($installer.ExitCode -eq 0) { $python = Find-Python }
            else { Write-Warn (T 'winget could not install Python (code {0}). Output: {1}' 'winget no ha podido instalar Python (c\u00f3digo {0}). Salida: {1}' @($installer.ExitCode, $wingetLog)) }
        }
    }
    if (-not $python) {
        Write-Fail (T 'Python 3.11 or newer was not found.' 'No se ha encontrado Python 3.11 o m\u00e1s reciente.')
        Write-Host ('    ' + (T 'Install it with winget:' 'Inst\u00e1lalo con winget:') + '  winget install -e --id Python.Python.3.12')
        Write-Host ('    ' + (T 'or download it from' 'o desc\u00e1rgalo de') + ' https://www.python.org/downloads/')
        Write-Host ('    ' + (T 'Then close this window, open a new one and run this installer again.' 'Despu\u00e9s cierra esta ventana, abre una nueva y vuelve a ejecutar este instalador.'))
        return
    }
    $pyVersion = (& $python -c "import sys; print('.'.join(str(n) for n in sys.version_info[:3]))")
    Write-Ok "Python $pyVersion  $python"

    # ------------------------------------------------------------ where Loro comes from
    $selfDir = ''
    if ($PSCommandPath) { $selfDir = Split-Path -Parent $PSCommandPath }
    if (-not $source -and $selfDir -and (Test-Path (Join-Path $selfDir 'pyproject.toml')) -and (Test-Path (Join-Path $selfDir 'server\loro_api'))) { $source = $selfDir }
    if (-not $source) {
        # The newest published release (pre-releases count), not the development branch; the branch is only the fallback (offline).
        $source = $DefaultSource
        try {
            $releases = Invoke-RestMethod -Uri 'https://api.github.com/repos/Izanx/Loro/releases?per_page=1' -TimeoutSec 15 -UseBasicParsing
            $tag = @($releases)[0].tag_name
            if ($tag -match '^v[0-9][0-9A-Za-z._-]*$') { $source = 'https://github.com/Izanx/Loro/archive/refs/tags/' + $tag + '.zip' }
        } catch { }
    }
    if (-not $source) {
        Stop-Install (T 'This installer has no download address yet. Pass one with --source or LORO_SOURCE.' 'Este instalador a\u00fan no tiene direcci\u00f3n de descarga. Indica una con --source o LORO_SOURCE.')
    }

    # ------------------------------------------------------------ install
    New-Item -ItemType Directory -Force -Path $loroHome | Out-Null
    $log = Join-Path ([IO.Path]::GetTempPath()) ('loro-install-' + [guid]::NewGuid().ToString('N') + '.log')
    $logErr = $log + '.err'
    function Invoke-Step([string]$label, [string]$exe, [string[]]$arguments) {
        $quoted = ($arguments | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '
        $process = Start-Process -FilePath $exe -ArgumentList $quoted -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError $logErr
        $null = $process.Handle  # keeps the exit code readable after it ends
        $frames = @('|', '/', '-', '\')
        $n = 0
        while (-not $process.HasExited) {
            Write-Host ("`r  " + $frames[$n % 4] + ' ' + $label) -NoNewline -ForegroundColor Yellow
            $n++
            Start-Sleep -Milliseconds 120
        }
        $process.WaitForExit()
        Write-Host ("`r" + (' ' * ($label.Length + 6)) + "`r") -NoNewline
        if ($process.ExitCode -ne 0) {
            Write-Fail $label
            foreach ($file in @($log, $logErr)) { if (Test-Path $file) { Get-Content $file -Tail 15 | ForEach-Object { Write-Host "    $_" } } }
            $text = ''
            foreach ($file in @($log, $logErr)) { if (Test-Path $file) { $text += (Get-Content $file -Raw -ErrorAction SilentlyContinue) } }
            if ($text -match '(?i)could not resolve|getaddrinfo|connection (refused|reset|timed out)|network is unreachable|ssl|certificate|max retries|proxy|timed out') {
                Write-Host ('    ' + (T 'It looks like a network problem. Check your connection (and proxy or VPN) and run the installer again.' 'Parece un problema de red. Comprueba tu conexi\u00f3n (y el proxy o la VPN) y vuelve a ejecutar el instalador.'))
            } elseif ($text -match '(?i)permission denied|access is denied|acceso denegado|no space left|not enough space') {
                Write-Host ('    ' + (T 'It could not write to disk (permissions or no space left). Free some space or use --home with a folder of yours.' 'No ha podido escribir en el disco (permisos o sin espacio). Libera espacio o usa --home con una carpeta tuya.'))
            }
            Stop-Install (T 'The installation stopped. Full output: {0}' 'La instalaci\u00f3n se ha detenido. Salida completa: {0}' @($log))
        }
        Write-Ok $label
    }

    # A venv that is old, or that an earlier failed run left without pip, is made again.
    if (Test-Path $venvPython) {
        & $venvPython -m pip --version *> $null
        if (($LASTEXITCODE -ne 0) -or -not (Test-Python $venvPython @())) { Remove-Item -Recurse -Force $venv }
    }
    if (-not (Test-Path $venvPython)) {
        & $python -m venv $venv *> $null
        $pipOk = $false
        if (Test-Path $venvPython) { & $venvPython -m pip --version *> $null; $pipOk = ($LASTEXITCODE -eq 0) }
        if (-not $pipOk) {
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $venv  # never leave half an environment
            Stop-Install (T 'Python could not create an environment.' 'Python no ha podido crear un entorno.')
        }
    }
    Write-Ok ((T 'Isolated environment' 'Entorno aislado') + "  $venv")

    Invoke-Step (T 'Installing Loro (a minute the first time)' 'Instalando Loro (un minuto la primera vez)') $venvPython @('-m', 'pip', 'install', '--upgrade', '--prefer-binary', '--disable-pip-version-check', $source)
    Remove-Item -Force -ErrorAction SilentlyContinue $log, $logErr

    # `loro` in every new terminal: a small bin folder with loro.cmd goes on the user's PATH (not the whole Scripts folder,
    # which would put the environment's python and pip first in every terminal).
    New-Item -ItemType Directory -Force -Path $binDir | Out-Null
    $oem = [System.Text.Encoding]::GetEncoding([System.Globalization.CultureInfo]::CurrentCulture.TextInfo.OEMCodePage)
    [System.IO.File]::WriteAllText((Join-Path $binDir 'loro.cmd'), ('@"' + $loroExe + '" %*' + "`r`n"), $oem)
    Remove-FromUserPath $scripts  # an earlier version of this installer put the Scripts folder there
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not (($userPath -split ';') -contains $binDir)) {
        [Environment]::SetEnvironmentVariable('Path', ($(if ($userPath) { $userPath.TrimEnd(';') + ';' } else { '' }) + $binDir), 'User')
    }
    if (-not (($env:Path -split ';') -contains $binDir)) { $env:Path = $env:Path + ';' + $binDir }
    Write-Ok ((T 'Command' 'Comando') + "  loro  $loroExe")
    Write-Host ''

    # ------------------------------------------------------------ hand over to the wizard
    $env:PYTHONIOENCODING = 'utf-8'
    & $loroExe setup @setupArgs
    if ($LASTEXITCODE -ne 0) { $global:LASTEXITCODE = $LASTEXITCODE }
}

try {
    Install-Loro -Arguments $args
}
catch [System.OperationCanceledException] {
    # The reason was already printed by Stop-Install.
    $global:LASTEXITCODE = 1
}
# Run as a file (`-File install.ps1`) the process must say whether it worked; through `irm | iex` there is no file and
# `exit` would close the user's terminal.
if ($PSCommandPath -and ([int]$global:LASTEXITCODE -ne 0)) { exit ([int]$global:LASTEXITCODE) }
