# Blender tools

Install Blender 4.2 or later. Set `DAEDALUS_BLENDER` to its absolute executable path before starting Daedalus, or put Blender on PATH. Windows also checks Blender Foundation under Program Files. The app uses the Python standard library. Blender supplies bpy and Cycles. Enable the glTF importer/exporter in Blender if needed.

Ask Daedalus to work in Blender directly from chat. Ask first reviews each operation. Autonomous requires approval for scripts unless Desktop Full control is active. Only approve scripts you understand. They run with your account permissions and can access files and the network.

## Background mode

Pass an absolute .blend path with every call. Each background call starts a fresh Blender process with factory settings and automatic script execution disabled. Work on a copy and close it in other editors. Background edits save immediately. The sibling .daedalus-undo directory holds one prior version and checksums. Undo refuses files that have changed since the edit. New projects need a filesystem with hard link support.

To exercise the tools, choose unused paths in an existing local directory and run the following calls in order. Replace C:/Temp with the chosen directory.

```json
[
	{"name":"blender_open","arguments":{"path":"C:/Temp/example.blend","create":true}},
	{"name":"blender_create","arguments":{"path":"C:/Temp/example.blend","name":"Box","kind":"cube"}},
	{"name":"blender_lighting","arguments":{"path":"C:/Temp/example.blend","name":"Key","kind":"point","location":"[2,2,4]"}},
	{"name":"blender_camera","arguments":{"path":"C:/Temp/example.blend","name":"View"}},
	{"name":"blender_preview","arguments":{"path":"C:/Temp/example.blend","output":"C:/Temp/example.png"}}
]
```

Inspect lists up to 200 objects. Modify accepts XYZ arrays encoded as strings, with Euler angles in degrees. Animate takes a JSON string such as `[{"frame":1,"location":[0,0,0]},{"frame":30,"location":[1,0,0]}]`. Material accepts linear RGBA. Render and preview write still PNG files from the active camera with CPU Cycles, bypassing compositing and sequencing. Use read_image to inspect the result. Import supports OBJ, STL, GLB and glTF. Export supports geometry-only OBJ, STL and binary GLB. Choose unused output paths for renders, exports and Save As.

## Live mode

1. Generate a random key locally with `python -c "import secrets; print(secrets.token_hex(32))"`. Keep it private. Anyone with the key and access to the mailbox can run Python as your user.
2. Set `DAEDALUS_BLENDER_KEY` to that value in the environment of both applications before launch. Use the same local account and one Blender instance.
3. Copy `tools/blender/_bridge.py` to a temporary file named `daedalus_live.py`. In Blender Preferences, open Add-ons, select Install from Disk, choose the copy and enable Daedalus Live. Repeat installation after updating the bridge.
4. Pass `"live": true` on every call in the sequence. Use blender_open to change projects after saving your work. All other calls require the active file to match the requested path. Live edits remain in memory until blender_save. Live undo uses Blender's own undo history and requires global undo.
5. Disable the add-on when finished. Turning off Daedalus tool access alone leaves the add-on running.

The add-on polls signed requests in `~/.daedalus/blender-live` on Blender's main thread. It opens no network port. Keep the directory private. Requests expire after 15 seconds in the queue. Once Blender claims a live request, stopping the client cannot interrupt the operation. Check the scene before retrying. Calls time out after ten minutes. A script or failed live operation can leave partial changes.
