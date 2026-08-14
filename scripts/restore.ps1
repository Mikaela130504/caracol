param([Parameter(Mandatory=$true)][string]$File)
if (-not (Test-Path -LiteralPath $File)) { throw "No existe: $File" }
Get-Content -Raw -AsByteStream -LiteralPath $File | docker compose exec -T db sh -c 'PGPASSWORD=$POSTGRES_PASSWORD pg_restore --clean --if-exists -U $POSTGRES_USER -d $POSTGRES_DB'

