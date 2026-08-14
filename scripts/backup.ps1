docker compose exec -T db sh -c 'PGPASSWORD=$POSTGRES_PASSWORD pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc' > "backups/manual-$(Get-Date -Format yyyyMMdd-HHmm).dump"

