# El Caracol — Sistema de inventario y ventas

Aplicación web monolítica para una tienda familiar en Ecuador. Incluye POS, compras, inventario, movimientos permanentes, arqueo de caja, dashboard, reportes PDF/Excel, auditoría, roles, accesibilidad y respaldos automáticos.

## Arquitectura

- **Django 5** concentra dominio, interfaz, autenticación y API interna. Para una sola tienda es más fácil de mantener y consume menos recursos que microservicios.
- **PostgreSQL 17** garantiza transacciones y bloqueos de fila para evitar ventas simultáneas por encima del stock.
- **Bootstrap + JavaScript** ofrecen una interfaz responsive sin una cadena de compilación adicional.
- **Gunicorn + WhiteNoise** sirven la aplicación. Docker Compose administra todo.

Los módulos principales viven en `store/`: modelos, servicios transaccionales, vistas, plantillas y archivos estáticos. `config/` contiene configuración de Django. `scripts/` contiene inicio, respaldo y restauración.

## Inicio rápido

Requisitos únicos: Docker Desktop, Git y un navegador.

1. Copie `.env.example` como `.env` (el repositorio ya incluye uno local funcional).
2. Para producción cambie obligatoriamente `POSTGRES_PASSWORD`, `SECRET_KEY`, `ALLOWED_HOSTS` y `CSRF_TRUSTED_ORIGINS`.
3. Ejecute:

```powershell
docker compose up --build
```

Abra <http://localhost:8000>.

Usuarios iniciales:

- Administrador: `Miguel Parrales` / `130504`
- Empleada: `Rosa` / `1234`

Cambie ambas contraseñas al ingresar en un entorno real. El comando `seed` es idempotente, aunque durante el arranque restablece estas claves para asegurar una instalación reproducible; retire las llamadas a `set_password` después del primer despliegue si desea administrarlas exclusivamente desde el sistema.

## Variables de entorno

| Variable | Función |
|---|---|
| `POSTGRES_*` | Base, usuario, clave, host y puerto de PostgreSQL |
| `SECRET_KEY` | Clave criptográfica de Django |
| `DEBUG` | `0` en producción |
| `ALLOWED_HOSTS` | Dominios separados por coma |
| `CSRF_TRUSTED_ORIGINS` | URLs públicas con esquema HTTPS |
| `APP_PORT` | Puerto publicado, predeterminado 8000 |

## Operación

```powershell
# Detener sin borrar datos
docker compose down

# Ver registros
docker compose logs -f web

# Actualizar tras descargar cambios
docker compose up -d --build
```

Los datos persisten en volúmenes Docker. Desactivar un producto conserva todos sus movimientos. Las compras y ventas se ejecutan en transacciones atómicas.

El módulo **Caja** permite abrir el día con dinero inicial, registrar egresos, calcular automáticamente dinero recibido, cambio, compras y saldo esperado, y cerrar con el valor contado y su diferencia. Solo el administrador puede acceder a esta información financiera.

## Respaldos y restauración

El servicio `backup` crea a diario un archivo en `backups/` y conserva 14 días. Para respaldo manual:

```powershell
./scripts/backup.ps1
```

Para restaurar, detenga temporalmente `web` para evitar escrituras y use:

```powershell
docker compose stop web backup
./scripts/restore.ps1 -File backups/manual-AAAAMMDD-HHMM.dump
docker compose start web backup
```

Pruebe restauraciones periódicamente y copie respaldos cifrados fuera del servidor.

## Despliegue en VPS

1. Instale Docker Engine y el complemento Compose en Ubuntu LTS.
2. Clone el proyecto, cree `.env` con claves fuertes y limite permisos del archivo.
3. Configure `ALLOWED_HOSTS=tienda.example.com` y `CSRF_TRUSTED_ORIGINS=https://tienda.example.com`.
4. Ejecute `docker compose up -d --build`.
5. Coloque Caddy, Nginx o Traefik delante del puerto 8000 con certificado TLS; permita en firewall solamente 22, 80 y 443. No publique PostgreSQL.
6. Configure copia externa de `backups/` y monitoreo de disco/contenedores.

## Mantenimiento y seguridad

- Cambie contraseñas iniciales, rote secretos y mantenga imágenes/dependencias al día.
- Aplique actualizaciones primero en una copia y verifique restauración.
- Use cuentas personales; no comparta el administrador.
- Revise bitácora, stock bajo y respaldos semanalmente.
- La compatibilidad con lector de barras ya funciona como entrada de teclado en el POS.
- Para múltiples sucursales, las operaciones ya guardan `branch`; una futura versión puede agregar stock por sucursal.
- La impresión de tickets puede partir de la venta registrada y una plantilla específica para la impresora instalada.

## Pruebas

```powershell
docker compose run --rm web python manage.py test
docker compose config
```
