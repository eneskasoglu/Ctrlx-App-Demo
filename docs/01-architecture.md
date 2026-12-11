# ctrlX Data Layer – Architecture

Ref: ctrlX AUTOMATION SDK 4.4.0 `doc/datalayer.md` · **[v]** = verified in PoC

## 1. Components

```mermaid
flowchart LR
    subgraph CORE["ctrlX CORE"]
        B(("broker"))
        P["PLC / Motion / System<br/>providers"] --> B
        A["Bertrandt Demo App<br/>client + provider"] <--> B
        N["Node-RED / Web UI<br/>clients"] <--> B
    end
    EXT["external app"] -- "tcp:// (TLS)" --> B
```

| Component | Role |
|---|---|
| Broker | routes requests by address to the best-matching provider |
| Provider | owns nodes, implements callbacks |
| Client | browse / read / write / metadata / subscribe |

Address: `framework/metrics/system/cpu-utilisation-percent` · types under `types/` · folders implicit **[v]**

## 2. Provider

```python
provider.register_node(address, ProviderNode(ProviderNodeCallbacks(
    on_create, on_remove, on_browse, on_read, on_write, on_metadata)))
provider.unregister_node(address)
```

| Property | Value |
|---|---|
| Wildcards | `*` one level, `**` sub-tree (last only) |
| Routing | specific > `*` > `**` |
| Concurrency | callbacks of one provider serialized |
| Storage | provider RAM, lost on restart **[v]** |
| Duplicate register | accepted → `unregister` deletes original node **[v]** |

## 3. Client

| Op | API |
|---|---|
| Browse | `browse_sync(addr)` |
| Read | `read_sync(addr)` |
| Write | `write_sync(addr, variant)` |
| Metadata | `metadata_sync(addr)` |
| Subscribe | `create_subscription_sync(props, on_notify)` → `subscribe(addr)` |
| Bulk | `create_bulk()` |
| JSON | `read_json_sync`, `write_json_sync` |

`*_sync` / `*_async` · Result: `OK`, `INVALID_ADDRESS`, `PERMISSION_DENIED`, `TYPE_MISMATCH`, `UNSUPPORTED` **[v]**

## 4. Variant

| Group | Types |
|---|---|
| Scalar | `BOOL8`, `INT8..INT64`, `UINT8..UINT64`, `FLOAT32/64`, `STRING`, `TIMESTAMP` |
| Array | `ARRAY_OF_<scalar>` |
| Complex | `FLATBUFFERS` (`.fbs` → `.bfbs`, JSON via `json_converter`), `RAW` |

Write type ≠ node type → `TYPE_MISMATCH` **[v]** · Metadata: `nodeClass`, `operations`, `unit`, `references` (`readType`, `writeType`)

## 5. Connection

| Runtime | Connection string |
|---|---|
| Snap on device | `ipc://` **[v]** |
| External / build VM | `tcp://user:pw@ip?sslport=8443` **[v]** |

TLS on HTTPS port · 2069/2070 obsolete · Web: JWT via reverse proxy, scope check in app

## 6. Demo app

| Page | Role | API |
|---|---|---|
| Read / Write | client | `browse_sync`, `read_sync`, `write_sync` |
| Subscription | client | `create_subscription_sync`, `subscribe`, `on_notify` |
| Provider | provider | `register_node`, `unregister_node` |
| App | – | journald, `$SNAP_COMMON/solutions/.../appdata.json` |

Refs: `doc/datalayer.md` · `doc/package-assets.md` · PyPI `ctrlx-datalayer` · GitHub `Ctrlx-App-Demo` `v2.0.1`
