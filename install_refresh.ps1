# Sets up refresh.py on this PC: a clone of the repo just for it, and a scheduled task that runs
# it once each time you sign in after starting the PC, without a window. Run again to repair either.
# To remove: Unregister-ScheduledTask 'Lotto Updater', then delete the clone's folder.
$ErrorActionPreference = 'Stop'
$repo = $PSScriptRoot
$clone = Join-Path (Split-Path $repo) 'Lotto Updater'
$python = Join-Path $repo '.venv\Scripts\python.exe'

if (-not (Test-Path $clone)) {
    git clone --quiet (git -C $repo remote get-url origin) $clone
    # Push the way the main checkout does, under a name that tells these commits apart.
    git -C $clone config user.name 'lotto-updater'
    git -C $clone config user.email (git -C $repo config user.email)
    foreach ($helper in git -C $repo config --get-all credential.https://github.com.helper) {
        # The first one is empty (it switches off Git's own sign-in window), which needs '""' here.
        git -C $clone config --add credential.https://github.com.helper $(if ($helper) { $helper } else { '""' })
    }
}

$trigger = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$trigger.Delay = 'PT2M'  # stay out of the way while everything else starts

$task = @{
    TaskName    = 'Lotto Updater'
    Description = 'Fetches new lottery data from BCLC and pushes it to GitHub (refresh.py in the lotto-calculator repo).'
    # A headless console: a hidden window would still flash up Windows Terminal.
    Action      = New-ScheduledTaskAction -Execute 'conhost.exe' -Argument "--headless `"$python`" refresh.py" -WorkingDirectory $clone
    Trigger     = $trigger
    Settings    = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
}
Register-ScheduledTask @task -Force | Select-Object TaskName, State
