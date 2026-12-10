# ctrlX Data Layer – Architecture

Part of the *ctrlX Data Layer Integration PoC* (Bertrandt Demo App).
Audience: developers who want to integrate an application with ctrlX AUTOMATION.

> Sources: ctrlX AUTOMATION SDK 4.4.0 documentation (`doc/datalayer.md`, sample apps) and
> tests with the Bertrandt Demo App on a ctrlX COREvirtual (VirtualControl).
> Statements marked **[verified]** were tested in this PoC.

---

## 1. What the ctrlX Data Layer is

The ctrlX Data Layer is the central data exchange of a ctrlX CORE. Every app on the
device (PLC, motion, fieldbus, system services, own apps) can **offer** data and
**use** data of other apps through it. The apps do not talk to each other directly;
all requests go through the Data Layer **broker**.

```mermaid
flowchart LR
    subgraph CORE["ctrlX CORE / COREvirtual"]
        B(("Data Layer<br/>broker"))
        P1["PLC app<br/>(provider)"] --> B
        P2["Motion / EtherCAT<br/>(provider)"] --> B
        P3["System metrics<br/>framework/...<br/>(provider)"] --> B
        A["Own app, e.g. Bertrandt Demo App<br/>(client + provider)"] <--> B
        N["Node-RED app<br/>(client)"] <--> B
        R["REST API / web UI<br/>(client)"] <--> B
    end
    EXT["External application<br/>(PC, MES, cloud)"] -- "TCP / HTTPS" --> B
```

- **Provider**: owns nodes and answers requests for them (read, write, browse, …).
- **Client**: uses nodes of any provider (browse, read, write, subscribe, …).
- One app can be both. The demo app is a client (Read / Write, Subscription pages)
  and a provider (Provider page).

---

## 2. Nodes and addresses

- Data is organised as a **tree of nodes**. A node is addressed by a path, e.g.
  `framework/metrics/system/cpu-utilisation-percent` or
  `sdk/py/provider/alldata/dynamic/int8`.
- A node is either a **value** (leaf) or a **folder** that only groups child nodes.
  Folders are created implicitly by the Data Layer from the registered addresses
  **[verified]**.
- A leading or trailing `/` is removed; providers never see it.
- Types themselves are nodes below `types/` (*type tree*), e.g. `types/datalayer/int8`.

---

## 3. Providers

| Topic | Behaviour |
|---|---|
| Registration | A provider registers an address together with a *provider node* object that implements the callbacks. |
| Wildcards | `*` = any name on one level, `**` = any sub-path (only at the end). Used when sub-nodes are not known at registration time. |
| Routing | A request goes to the **best matching** registration: specific path before `*`, `*` before `**`. |
| Browse | Answered by the Data Layer itself from the registered addresses; only wildcard providers are asked additionally. |
| Serialisation | All callbacks of one provider are called **one after the other**, never in parallel. No locking needed between callbacks of the same provider. |
| Stateless | Each request must be handled on its own; no client context is stored between requests. |
| Value storage | The value lives in the **provider's memory**. It is lost when the provider app restarts unless the app stores it itself **[verified]**. |

**Provider callbacks**

| Callback | Purpose | Changes state |
|---|---|---|
| `onCreate` | create a new object (e.g. an axis) | yes |
| `onRemove` | remove an object | yes |
| `onBrowse` | list child nodes (wildcard providers only) | no |
| `onRead` | return the current value | no |
| `onWrite` | set a new value of an existing node | yes |
| `onMetadata` | return the metadata of the node | no |

> **Important [verified]:** The Data Layer accepts a second registration of an address that
> another app already provides. Reads still go to the original provider, but when the second
> registration is **unregistered, the original node disappears as well**. An app must therefore
> check that an address is free before registering it (the demo app does this:
> `ADDRESS_IN_USE`). See *Lessons Learned*.

---

## 4. Clients and operations

| Operation | Python API (`ctrlxdatalayer`) | Description |
|---|---|---|
| Browse | `client.browse_sync(address)` | names of the child nodes |
| Read | `client.read_sync(address)` | current value, once |
| Write | `client.write_sync(address, variant)` | set a value (if the provider allows it) |
| Metadata | `client.metadata_sync(address)` | description, unit, allowed operations, type references |
| Create / Remove | `client.create_sync(...)`, `client.remove_sync(address)` | only if the provider implements `onCreate` / `onRemove` |
| Subscribe | `client.create_subscription_sync(properties, callback)` + `subscription.subscribe(address)` | the Data Layer pushes changed values to a callback at the publish interval |
| Bulk | `client.create_bulk()` | several reads/writes in one request |
| JSON | `client.read_json_sync(...)`, `client.write_json_sync(...)` | read/write a value as JSON text (type conversion by the Data Layer) |

All operations exist as synchronous (`*_sync`) and asynchronous (`*_async`) variants
(checked against the installed `ctrlx-datalayer` 3.5 package).
Results are returned as a `Result` code, e.g. `OK`, `INVALID_ADDRESS`,
`PERMISSION_DENIED`, `TYPE_MISMATCH`, `UNSUPPORTED` **[verified]**.

---

## 5. Values: Variant and types

Every value is transported as a **Variant** = type + data.

| Group | Types |
|---|---|
| Scalars | `BOOL8`, `INT8` … `INT64`, `UINT8` … `UINT64`, `FLOAT32`, `FLOAT64`, `STRING`, `TIMESTAMP` |
| Arrays | `ARRAY_OF_<scalar>` for every scalar type, incl. `ARRAY_OF_TIMESTAMP` |
| Complex | `FLATBUFFERS` (structured data), `RAW` (bytes) |

- A write must use **the same type** as the node; otherwise the provider answers
  `TYPE_MISMATCH` **[verified]**. A client therefore usually reads the node first to
  learn its type (as the demo app does).
- **Flatbuffers** are used for structured data (e.g. axis state, configuration).
  The schema (`.fbs`) is compiled into a binary schema (`.bfbs`) that the provider
  registers as a type. With this schema the Data Layer can convert a flatbuffer
  to **JSON and back** (`json_converter`), so clients can work with JSON.

---

## 6. Metadata

Each node can describe itself (flatbuffer `metadata.fbs`):

| Field | Meaning |
|---|---|
| `nodeClass` | resource (value), method (command) or type |
| `operations` | allowed operations: read, write, create, delete, browse |
| `description`, `descriptionUrl`, `displayName`, `unit` | documentation for UIs |
| `references` | links to other nodes, e.g. `readType` / `writeType` → type of a flatbuffer node |

UIs such as the ctrlX Data Layer browser use the metadata to show only the allowed
actions and to decode flatbuffers.

---

## 7. Connections

| Scheme | Connection string | Used when |
|---|---|---|
| In-process | `""` | client in the same process as the broker |
| IPC | `ipc://` | **app running as a snap on the device** (via the snap `datalayer` content interface) **[verified]** |
| TCP | `tcp://user:password@ip?sslport=8443` | app running **outside** the device, e.g. in the App Build Environment or on a PC **[verified]** |

- The TCP connection is authenticated with a ctrlX user and secured with TLS on the
  HTTPS port (default 443; 8443 for a COREvirtual with port forwarding). The old
  direct ports 2069 (client) / 2070 (provider) are obsolete.
- The same app code works in both cases; only the connection string changes
  (`get_client()` / `get_provider()` in the SDK helper choose it automatically).
- A ctrlX COREvirtual seen from the App Build Environment (QEMU VM) has the address
  `10.0.2.2`.

---

## 8. Security

- Access over TCP requires a **ctrlX user**; the user's permissions apply.
- Web apps on the device are reached through the ctrlX **reverse proxy** and receive a
  **bearer token (JWT)** of the logged-in user. The app checks the token's **scopes**
  (declared in its `package-manifest.json`) and enables only the allowed functions
  (demo app: read-only vs. read/write).
- An app running as a snap uses IPC and is trusted by the device; it is not limited by
  the permissions of the web user. The app itself must enforce them.

---

## 9. How the demo app uses the architecture

```mermaid
flowchart LR
    U["Browser<br/>(ctrlX user)"] -- "HTTPS + token" --> RP["ctrlX reverse proxy"]
    RP -- "unix socket" --> W["Web server<br/>(Python)"]
    subgraph APP["Bertrandt Demo App (snap)"]
        W --> C["Data Layer client<br/>browse / read / write / subscribe"]
        W --> PR["Data Layer provider<br/>own nodes, App Data nodes"]
        W --> F["App Data files<br/>appdata.json, nodes.json"]
    end
    C <-- "ipc://" --> B(("Data Layer broker"))
    PR <-- "ipc://" --> B
```

| Page | Data Layer role | Main calls |
|---|---|---|
| Read / Write | client | `browse_sync`, `read_sync`, `write_sync`, `metadata_sync` (flatbuffers) |
| Subscription | client | `create_subscription_sync`, `subscribe`, notify callback |
| Provider | provider | `register_node`, `unregister_node`, `onRead` / `onWrite` callbacks |
| App | – (logbook, persistence) | systemd journal, files in the active solution |

---

## 10. References

- ctrlX AUTOMATION SDK documentation: `doc/datalayer.md` (concepts), `doc/package-assets.md` (manifest, menus, proxy)
- Python API: package `ctrlx-datalayer` (`ctrlxdatalayer.client`, `.provider`, `.subscription`, `.variant`)
- .NET API: `doc/api/net`; Node.js: npm `@boschrexroth`; Go: `github.com/boschrexroth/ctrlx-datalayer-golang`
- SDK samples used in this PoC: `samples-python/webserver`, `datalayer.client.browse`, `datalayer.client.sub`,
  `datalayer.provider.all-data`, `logbook`, `appdata`
- Flatbuffers: https://google.github.io/flatbuffers/
- Demo app source: GitHub repository `Ctrlx-App-Demo` (tag `v2.0.1`)
