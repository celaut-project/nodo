# Revisión manual del nodo

Lista de verificación para repasar a mano todos los procesos del nodo.
Marca `[x]` cuando un punto esté validado de principio a fin.

**Cómo validar un punto.** Sigue el camino completo: entrada → autenticación y
límites → lógica → base de datos y ledger → efectos secundarios → respuesta.
Después mira el camino de error: ¿qué código de estado devuelve? ¿Queda algo a medias?
¿Se devuelve el dinero?

**Preguntas que valen para todos los puntos:**

- **Contrato.** ¿Coincide con el comentario de `contract/celaut.proto`?
- **Autenticación.** ¿Quién puede llamar? Compara con la tabla de autenticación del proto
  (`client`, `token`, `local-address`, `none`).
- **Dinero.** ¿Cada movimiento de MU deja un movimiento en el ledger? ¿Se puede doble
  gasto, o repetir la llamada (idempotencia)?
- **Concurrencia.** ¿Hay carrera con el bucle del manager? ¿Se toman los locks en el orden
  correcto?
- **Abuso.** ¿Hay límite de tamaño, de número, de tiempo o de ritmo?
- **Fallo parcial.** Si el proceso muere a mitad, ¿qué recupera el arranque?
- **Pruebas.** ¿Hay un test que cubra el camino feliz y el de error?

---

## 0. Transversal (revisar antes que los RPCs)

Los RPCs se apoyan en estas piezas; un fallo aquí afecta a todos.

- [ ] Envoltorio `Buffer` en streaming: `BeeClient.parse_one` / `respond`, índices por RPC
      (`rpc_input`), timeouts de lectura (`src/utils/bee_client.py`,
      `src/gateway/client_gate.py:83`)
- [ ] `require_caller` / `require_father` / `parse_with_client`: orden de las comprobaciones,
      qué pasa con `client_id` vacío o ajeno (`src/gateway/client_gate.py:169-243`)
- [ ] Límite de ritmo por cliente y cuarentena (`_ClientCallWindow`,
      `src/gateway/client_gate.py:100`)
- [ ] Identidad del nodo y firma: `Signed`, codificación canónica, anti-replay
      (`src/identity/*`, `docs/CANONICAL_ENCODING.md`, `manager.py:449`)
- [ ] TLS: certificado ligado a la clave del nodo (`src/identity/tls_identity.py`,
      `grpc_transport.py`)
- [ ] Contexto onion: `OnionOriginInterceptor`, que el origen del llamante no se pueda
      falsear (`src/gateway/onion_server.py`)
- [ ] Política de red / dominios de comunicación (`src/utils/network_policy.py`,
      `src/routing/policy.py`)
- [ ] Capa de base de datos: `SQLConnection`, migraciones, transacciones, bloqueos
      (`src/database/*`)
- [ ] Ledger de movimientos: cada MU entra y sale con su motivo
      (`src/database/ledger.py`, `manager.py:702-800`)
- [ ] Aritmética monetaria: enteros, redondeos, conversión de unidades
      (`src/utils/monetary.py`, `integer_text.py`, `payment_system/mu_conversion.py`)
- [ ] Configuración: validación y valores por defecto (`src/utils/config.py`,
      `config_validation.py`, `docs/CONFIG.md`)

---

## 1. RPCs del servicio `Gateway`

Cada RPC está en `src/gateway/gateway.py` salvo que se diga otra cosa.
`contract/celaut.proto:1561-1693` define el contrato.

### 1.1 Ciclo de vida del servicio

- [ ] **StartService** — `iterables/start_service_iterable.py`,
      `abstract_input_service_iterable.py`
  - [ ] Lectura de Client, servicio (hashes o completo), Configuration, RecursionGuard
  - [ ] Idempotencia con `StartReference` (`utils/start_ref.py`; `orphan_starts.py`)
  - [ ] Servicio desconocido: error con los formals que faltan en los detalles
  - [ ] Guardia de recursión (`docs/RECURSION_GUARD.md`)
  - [ ] Elección local o delegada (`launcher/launch_service.py`,
        `local_execution/`, `delegate_execution/`)
  - [ ] Balanceo de pares (`src/balancers/*`)
  - [ ] Reserva de recursos y de disco; qué pasa si falla a mitad del lanzamiento
  - [ ] Cobro inicial y precio de lanzamiento fijado (`launch_*_bp`, cota de precio)
  - [ ] Recibo de inicio firmado (`identity/execution_receipt.py`)
  - [ ] Red de la instancia, firewall, `__config__.gateway`
  - [ ] Shares revivables (#690) (`manager/shares.py`)
- [ ] **StopService** — `manager/stopping.py`, `manager.py:1348-1565`
  - [ ] `require_father`: el padre es un cliente o una instancia
  - [ ] Aviso (notice) declarado por el servicio y `finish_due_stops` (#645)
  - [ ] Reembolso del saldo sobrante al padre
  - [ ] Token desconocido: Refund 0, sin error
  - [ ] Instancia delegada a otro nodo: se detiene también allí
- [ ] **ModifyDeposit** — `manager.py:1607-1700`
  - [ ] Diferencia positiva y negativa: de dónde sale el dinero y a dónde va
  - [ ] No poder dejar el saldo por debajo de lo que ya se debe
  - [ ] Cliente padre exigido en ambos sentidos
- [ ] **ModifyServiceSystemResources** — `gateway.py:312`, `manager/modify_resources.py`
  - [ ] Llamada local (por dirección) frente a remota (por token)
  - [ ] Cambio de CPU, memoria, disco; hot-plug (`virtualizers/ch/hotplug.py`)
  - [ ] Hibernar y despertar (`manager/hibernation.py`); rechazo del despertar si el
        share terminó (#690)
  - [ ] Cobro de la comisión al saldo de la instancia
  - [ ] Límites del host (`utils/host_limits.py`)

### 1.2 Consultas de servicio y recursos

- [ ] **GetServiceEstimatedCost** — `iterables/estimated_cost_iterable.py`
  - [ ] No arranca nada; ignora RecursionGuard
  - [ ] Oferta firmada; motivo claro cuando no puede correr el servicio
  - [ ] Coherente con lo que luego cobra `StartService`
- [ ] **GetResourceAvailability** — `iterables/resource_availability_iterable.py`
  - [ ] Contenedor parcial; la arquitectura es obligatoria
- [ ] **GetService** — `iterables/get_service_iterable.py`
  - [ ] Devuelve hashes y servicio con los índices de `StartService`
  - [ ] Límite de tamaño de lo que se sirve
- [ ] **GetMetrics** — `gateway.py:471`, `manager/metrics.py`
  - [ ] Solo con token de instancia; qué estado y qué saldo se revelan
- [ ] **ServiceTunnel** — `gateway.py:561`, `src/tunneling/*`
  - [ ] `TunnelRequest` frente a `Uri` (modo sin token y su política)
  - [ ] Códigos de estado: `PERMISSION_DENIED`, `RESOURCE_EXHAUSTED`, `UNAVAILABLE`,
        `INVALID_ARGUMENT`
  - [ ] Cierre de la mitad de escritura (stream) y datagramas
  - [ ] Cobro de tráfico y tope de tráfico del nodo
  - [ ] `TunnelCheckpoint` firmados, y el último al cerrar
  - [ ] Túneles encadenados a través de nodos delegados

### 1.3 Pares y red

- [ ] **GetPeerInfo** — `gateway/utils.py:552`
  - [ ] Anuncio firmado con caché y TTL; invalidación cuando cambia
        (`announcement_digest`)
  - [ ] URIs publicadas por interfaz: sin direcciones de loopback ni de bridge de guests
- [ ] **ListPeers** — `iterables/list_peers_iterable.py`
  - [ ] Respeta la opción de no compartir pares; límite de cantidad
  - [ ] Reenvía los anuncios sin cambiarlos
- [ ] **IntroducePeer** — `gateway.py:240`, `manager.py:409-700`
  - [ ] Verificación de firma y anti-replay
  - [ ] Almacén de pares y de URIs (`_store_peer_uris`)
  - [ ] Aceptación de contratos (`_accept_contract`)
  - [ ] Protección contra inundación de pares falsos
- [ ] **ResolveNetwork** — `gateway.py:144`, `manager/networks.py`,
      `network_discovery.py`
  - [ ] Rechazo de redes con ajustes que cambian el dominio
  - [ ] Llamante local: coincidencia con lo que declara su servicio
  - [ ] No pregunta a otros nodos
- [ ] **LocateShare** — `gateway.py:217`, `manager/share_location.py`
  - [ ] Solo shares de red, nunca los de padre a hijo

### 1.4 Clientes y pagos

- [ ] **GenerateClient** — `gateway.py:264`, `manager.py:812-940`,
      `gateway/client_pow.py`
  - [ ] `client_id` propuesto; unión a un par con `Signed Client`
  - [ ] Flujo `PoWRequired` → reintento con desafío y solución
  - [ ] Dificultad y tope de clientes gratuitos (`work_free_clients`, `clients_per_difficulty_step`)
- [ ] **AssociateClient** — `gateway.py:295`, `manager.py:954`
  - [ ] Requiere un `IntroducePeer` previo
  - [ ] No permite robar el `client_id` de otro
- [ ] **GenerateDepositToken** — `gateway.py:423`, `payment_system/deposits.py`
  - [ ] Llamante local con `client_id` vacío: paga a su propio saldo
  - [ ] Unicidad y caducidad del token
- [ ] **Payable** — `gateway.py:437`, `payment_system/payment_process.py`
  - [ ] Examen del ledger (Ergo, Bitcoin) y número de confirmaciones
  - [ ] Cada token se acepta una sola vez; carrera entre dos `Payable` iguales
  - [ ] Importe pagado frente a importe acreditado; conversión a MU
- [ ] **GetClientMetrics** — `gateway.py:483`
  - [ ] No se puede leer con token de instancia
- [ ] **GetBalanceStatement** — `gateway.py:505`, `manager/balance_statement.py`,
      `statement_check.py`
  - [ ] Cuenta propia, hija o descendiente (`instance_ref`)
  - [ ] Cobro escrito como movimiento antes de responder
  - [ ] `RESOURCE_EXHAUSTED`, `PERMISSION_DENIED`, `NOT_FOUND`, `UNIMPLEMENTED`
  - [ ] Paginación y marcas (`Mark`); firma del extracto

### 1.5 Reputación

- [ ] **GetReputationProofs** — `iterables/reputation_proofs_iterable.py`
  - [ ] Primero la prueba propia; las ajenas sin cambios; límite de cantidad
- [ ] **PushReputationProof** — `iterables/push_reputation_proof_iterable.py`
  - [ ] Rechazo antes de leer; verificación igual que en la descarga
  - [ ] Nodo que no acepta pushes: rechaza siempre
  - [ ] `reputation_system/offchain_proof.py`, `offchain_limits.py`, `fault_proofs.py`

---

## 2. Servicios de extensión

`src/gateway/extension_services.py`; contratos en `contract/extensions/`.

- [ ] **Chat.Send** — `manager/chat.py`, `identity/chat_signature.py`
  - [ ] Firma del mensaje; límites de tamaño y de ritmo; evidencia (`docs/CHAT_EVIDENCE.md`)
- [ ] **Chat.GetThread** — control de quién puede leer cada hilo
- [ ] **Observe.Watch** (stream) — `iterables/observe_iterable.py`
  - [ ] Qué se observa y quién puede; cierre del stream; límite de observadores

---

## 3. Arranque y parada del daemon (`src/serve.py`)

- [ ] Puerto del gateway: regla de firewall reaplicada en cada arranque; verificación
      desde el bridge (`_open_gateway_port`, `_verify_gateway_ports`)
- [ ] Rechazo de arranque (`_refuse_to_start`) con aviso al operador
- [ ] Puerto plaintext: solo en la dirección del bridge, nunca en `[::]`; no fatal
- [ ] Modo oculto (`hidden_mode`): solo loopback
- [ ] Barrido de restos: namespaces de sondas, tablas de firewall antiguas
- [ ] Recuperación tras caída: `fail_running_start_refs`, túneles delegados
      (`delegated_endpoints.restore`), túneles desacoplados, snapshot de túneles entrantes
- [ ] Orden de arranque: onion y Tor → manager → servidor gRPC
- [ ] Parada limpia (SIGTERM): qué pasa con las instancias y con los hilos
- [ ] Arranque tras reinicio del equipo: las instancias vivas se revividen o se marcan

---

## 4. Bucle de mantenimiento (`src/manager/maintain.py`)

`_manager_loop` / `_manager_pass`. Revisar primero el bucle y después cada tarea.

- [ ] **Bucle:** protección contra excepciones (`_manager_loop`), backoff y contador de
      intervalo largo; una tarea que se cuelga no debe parar el resto
- [ ] Inicio: `init_interfaces`, `check_dev_clients`, `check_ergo_node_availability`,
      envío de reputación al inicio

### 4.1 Cobro y vida de las instancias

- [ ] `maintain_vmachines` — cobro por tick, precio con escasez y cota (#636),
      fallo interno, suspensión por saldo
- [ ] `_charge_hibernated` — cobro de las hibernadas
- [ ] `stopping.finish_due_stops` — paradas con aviso (#645)
- [ ] `revive_suspended_instances` — backoff de reintento y fallos de revive
- [ ] `reap_expired_suspensions` — gracia, `REVIVE_FAILURE_GRACE_SECONDS`, reembolso
- [ ] `enforce_suspension_caps` / `reclaim_suspended_disk` /
      `reclaim_suspended_address` — recuperación de recursos bajo presión
- [ ] `sweep_dead_instances` — directorios huérfanos (`utils/dead_instances.py`)
- [ ] `sweep_balance_movements` — poda de movimientos antiguos
- [ ] `enforce_activity_window` — ventana de actividad y compromisos rotos
- [ ] `closing_check`, `integrity` — comprobaciones de cierre e integridad

### 4.2 Instancias delegadas y pares

- [ ] `maintain_delegated_instances` / `_read_child` / `settle_child` — lectura del
      extracto del par, comparación con el cobro propio, parada si falta saldo
- [ ] `_check_our_account` — verificación de nuestra cuenta en cada par
- [ ] `close_orphaned_delegated_endpoints`
- [ ] `peer_deposits` — recarga automática, penalización de pares caídos
  - [ ] Cuánto se envía a cada par al recargar (#529): solo lo que falta hasta el depósito
        completo (comisión / `MAX_FEE_OVERHEAD`), y recarga por debajo de `REFILL_BELOW`.
        La comisión puede superar `MAX_FEE_OVERHEAD` (2,5 % con los valores por defecto):
        revisar las cifras en cada cadena
- [ ] `maintain_clients` y `top_up_unlimited_clients` — clientes de desarrollo
- [ ] `balance_on_other_peer`, `instance_metrics_on_peer` (`manager/metrics.py`)

### 4.3 Servicios deseados

- [ ] `drain_wanted_inbox` — buzón de archivos de `nodo get`
- [ ] `check_wanted_service` / `fetch_service_from_peers` — descarga con vigilancia de
      inactividad, penalización del par que falla, reintentos
- [ ] Fuentes publicadas (`core_services/source_download.py`,
      `source_application.py`) y `AUTO_ACQUIRE`

### 4.4 Ticks periódicos con autolimitación

Cada uno debe limitar su propio ritmo y no lanzar excepciones.

- [ ] `scheduler_tick` — fallback de baja demanda (`core_services/low_demand.py`)
- [ ] `energy_tick` — muestreo de energía (`manager/energy/*`)
- [ ] `donations_tick` — indexador de donaciones (`payment_system/donations/*`)
- [ ] `onchain_reputation_tick` — reputación on-chain
- [ ] `offchain_reputation_tick` — pruebas de reputación off-chain
- [ ] `gossip_pull_tick` / `gossip_push_tick` — descubrimiento de pares
- [ ] `chat_sync_tick` — respuestas de los pares
- [ ] `announcement_change_tick` — aviso a los pares cuando cambia el anuncio
- [ ] Ledgers: `manager/ledger_discovery.py`, `payment_system/ledger_balancer.py`
- [ ] Dinero: barrido a cartera fría (`payment_system/sweeps.py`,
      `contracts/ergo/interface.py:660`, `contracts/bitcoin/interface.py:1023`)

---

## 5. Virtualización y aislamiento

- [ ] Selección del backend (`virtualizers/selection.py`, `registry.py`, `docs/BACKENDS.md`)
- [ ] Construcción del rootfs, initramfs y bundle (`microvm/rootfs.py`, `initramfs.py`,
      `bundle.py`)
- [ ] Lanzamiento Cloud Hypervisor (`virtualizers/ch/execute.py`)
- [ ] Red del guest: bridge, direcciones, firewall por VM (`microvm/network.py`,
      `microvm/firewall.py`)
- [ ] Límites con cgroups (`microvm/cgroups.py`, `limits.py`)
- [ ] Shares de ficheros con virtiofs (`microvm/shares.py`, `virtiofsd.py`,
      `docs/SHARED_FILESYSTEMS.md`)
- [ ] Detección de caída y pánico del guest (`guest_panic.py`, `runtime_state.py`)
- [ ] Terminación forzada y limpieza (`microvm/kill.py`)
- [ ] `maintain` y `sweep_orphans` (`microvm/maintain.py`): procesos y recursos huérfanos
- [ ] Aislamiento: un guest no alcanza otro guest ni el host salvo lo declarado

---

## 6. Pagos, precios y reputación (revisión de dominio)

- [ ] Funciones de coste y precios (`utils/cost_functions/*`, `docs/PRICING.md`)
- [ ] Cota de precio y su historial (`price_bound.py`, `price_history.py`)
- [ ] Contratos de pago: Ergo, Bitcoin, simulador (`payment_system/contracts/*`)
- [ ] Recibos de ejecución y declaraciones (`identity/execution_receipt.py`,
      `receipt_statement.py`, `docs/EXECUTION_RECEIPTS.md`)
- [ ] Donaciones (`payment_system/donations/*`, `docs/DONATIONS.md`)
- [ ] Reputación: razones, opiniones, límites (`reputation_system/*`,
      `docs/REPUTATION.md`)
- [ ] Balanceadores de ejecución y de coste estimado (`src/balancers/*`)

---

## 7. Enrutado y red de transporte

- [ ] Backends de enrutado: clearnet, Tor, HTTP por túnel (`src/routing/*`)
- [ ] Servicio onion y claves (`routing/onion_key.py`, `tor.py`)
- [ ] Instalación de Tor (`routing/tor_install.py`)
- [ ] Túneles entrantes y salientes (`src/tunneling/*`, `docs/TUNNELING.md`)
- [ ] Redes remotas y plantillas (`manager/network_templates.py`,
      `network_defaults.py`, `pow_networks.py`)

---

## 8. CLI y comandos de operador (`src/commands/`)

El CLI llama al gateway o toca la base de datos directamente. Los puntos de riesgo
están en los comandos que escriben o que borran.

**Destructivos o que mueven dinero:**

- [ ] `kill`, `burnall`, `remove`, `prune`, `db_reset`
- [ ] `pay`, `modify_deposit`, `increase_peer_deposit`, `credit_client`
- [ ] `hibernate`, `force_execution`, `execute`
- [ ] `config_edit`, `update`, `integrity`

**Entrada de datos:**

- [ ] `get_service`, `download`, `publish`, `import_bee`, `export_bee`, `export_raw`
- [ ] `invite`, `connect`, `disconnect`, `peers`, `clients`

**Solo lectura (revisar que de verdad no escriban):**

- [ ] `status`, `instances`, `services`, `history`, `tx_history`, `reputation`,
      `receipt`, `statement`, `estimate`, `inspect_service`, `logs`, `observe`,
      `resources`, `storage`, `doctor`

**Instalación y red del host:**

- [ ] `install.sh`, `uninstall.sh`; firewall (`setup_firewalld`, `firewall_compat`,
      `assign_gateway_port`, `nat_guide`); `tor`, `tunnel`, `tunnels`, `daemon`

---

## 9. Persistencia y migraciones

- [ ] Migraciones de esquema: idempotentes y reversibles en lo posible
      (`database/migrate.py`)
- [ ] Atomicidad de las operaciones que mueven saldo (ledger + saldo en una transacción)
- [ ] Integridad entre la base de datos y el disco (instancias, servicios, shares)
- [ ] Copia de seguridad y restauración (`compat.json`, `docs/`)
- [ ] Bloqueos de instancia (`utils/instance_lock.py`) y de delegación
      (`manager.py:1566`)

---

## 10. Escenarios de fallo transversales

Probar de extremo a extremo, no solo leer el código.

- [ ] Caída del daemon en medio de un `StartService` (cliente reintenta con la misma
      `StartReference`)
- [ ] Caída del daemon en medio de un `Payable`
- [ ] Par delegado que desaparece con instancias en curso
- [ ] Disco lleno; memoria agotada; CPU saturada
- [ ] Reloj del sistema con saltos (anti-replay, gracia, ventanas)
- [ ] Saldo que llega justo a cero durante el cobro
- [ ] Dos llamadas iguales y simultáneas (`StopService`, `Payable`, `ModifyDeposit`)
- [ ] Llamante malicioso: mensajes enormes, streams que no cierran, `client_id` ajenos
- [ ] Cambio de IP pública / cambio de red del nodo
- [ ] Actualización del nodo con instancias vivas (`compat.json`)
