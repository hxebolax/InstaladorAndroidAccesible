"""Genera los parches de «TWRP accesible» contra TeamWin/android_bootable_recovery (android-12.1).

Uso::

	python twrp_accesible/generar_parches.py <carpeta del clon de android_bootable_recovery>

Lee los archivos originales del clon, aplica las sustituciones exactas de
abajo y escribe ``twrp_accesible/parches/*.patch`` en formato unificado
(aplicables con ``git apply`` o ``patch -p1`` desde ``bootable/recovery``).
Si el código de partida no coincide (otra rama u otro commit), el script lo
dice y no da el parche por bueno.

Referencia usada: commit 5c3d206a5eeb3d446bcda8248a405a4b278bab5c (rama android-12.1).
"""

from __future__ import annotations

import difflib
import sys
from pathlib import Path

DESTINO = Path(__file__).resolve().parent / "parches"

ORSCMD = [
	(
		'\tsprintf(command, "%s", argv[1]);\n'
		"\tfor (index = 2; index < argc; index++) {\n"
		'\t\tsprintf(command, "%s %s", command, argv[index]);\n'
		"\t}\n",
		"\t// TWRP accesible: la orden se compone sin solapar origen y destino\n"
		"\t// (el sprintf original usaba el mismo búfer: comportamiento indefinido).\n"
		"\tmemset(command, 0, sizeof(command));\n"
		'\tsize_t usado = (size_t) snprintf(command, sizeof(command), "%s", argv[1]);\n'
		"\tfor (index = 2; index < argc && usado < sizeof(command) - 1; index++) {\n"
		'\t\tusado += (size_t) snprintf(command + usado, sizeof(command) - usado, " %s", argv[index]);\n'
		"\t}\n",
	),
	(
		"\t\twhile (write_fd < 0)\n\t\t\twrite_fd = open(ORS_INPUT_FILE, O_WRONLY);\n\t}",
		"\t\t// TWRP accesible: espera con pausa y tiempo máximo (60 s) en vez de un\n"
		"\t\t// bucle activo infinito, para que el PC detecte que TWRP no responde.\n"
		"\t\tint intentos = 0;\n"
		"\t\twhile (write_fd < 0 && intentos < 600) {\n"
		"\t\t\tusleep(100000);\n"
		"\t\t\twrite_fd = open(ORS_INPUT_FILE, O_WRONLY);\n"
		"\t\t\tintentos++;\n"
		"\t\t}\n"
		"\t\tif (write_fd < 0) {\n"
		'\t\t\tprintf("__TWRC__=124\\n");\n'
		"\t\t\treturn 124;\n"
		"\t\t}\n"
		"\t}",
	),
	(
		"\tmemset(&result, 0, sizeof(result));\n"
		"\twhile (read(read_fd, &result, sizeof(result)) > 0) {\n"
		"\t\tresult[510] = '\\n';\n"
		"\t\tresult[511] = '\\0';\n"
		'\t\tprintf("%s", result);\n'
		"\t\tmemset(&result, 0, sizeof(result));\n"
		"\t}\n"
		"\tclose(write_fd);\n"
		"\tclose(read_fd);\n"
		"\treturn 0;\n"
		"}",
		"\t// TWRP accesible: se lee sin pisar los dos últimos bytes de cada bloque y\n"
		"\t// se devuelve como código de salida el resultado real (__TWRC__=n).\n"
		"\tint codigo = 0;\n"
		"\tchar cola[64] = {0};\n"
		"\tssize_t leidos;\n"
		"\tmemset(&result, 0, sizeof(result));\n"
		"\twhile ((leidos = read(read_fd, &result, sizeof(result) - 1)) > 0) {\n"
		"\t\tresult[leidos] = '\\0';\n"
		'\t\tprintf("%s", result);\n'
		"\t\tchar unido[sizeof(cola) + sizeof(result)];\n"
		'\t\tsnprintf(unido, sizeof(unido), "%s%s", cola, result);\n'
		'\t\tconst char *marca = strstr(unido, "__TWRC__=");\n'
		"\t\tif (marca != NULL)\n"
		"\t\t\tcodigo = atoi(marca + 9);\n"
		"\t\tsize_t largo = strlen(unido);\n"
		'\t\tsnprintf(cola, sizeof(cola), "%s", largo > sizeof(cola) - 1 ? unido + largo - (sizeof(cola) - 1) : unido);\n'
		"\t\tmemset(&result, 0, sizeof(result));\n"
		"\t}\n"
		"\tclose(write_fd);\n"
		"\tclose(read_fd);\n"
		"\treturn codigo;\n"
		"}",
	),
]

ORS = [
	(
		"\t\t\t\tif ((int) *val_start == 51)\n\t\t\t\t\tval_start++; //get rid of = at the beginning",
		"\t\t\t\tif (*val_start == '=')\n\t\t\t\t\tval_start++; //get rid of = at the beginning (TWRP accesible: antes comparaba con 51, el carácter '3')",
	),
	(
		'\t\t\t\t\tPartitionManager.Wipe_By_Path("/cache");\n',
		'\t\t\t\t\tret_val = PartitionManager.Wipe_By_Path("/cache") ? 0 : 1;  // TWRP accesible\n',
	),
	(
		'\t\t\t\t\tPartitionManager.Wipe_By_Path("/system");\n\t\t\t\t\tPartitionManager.Update_System_Details();\n',
		'\t\t\t\t\tret_val = PartitionManager.Wipe_By_Path("/system") ? 0 : 1;  // TWRP accesible\n\t\t\t\t\tPartitionManager.Update_System_Details();\n',
	),
	(
		"\t\t\t\t\tPartitionManager.Wipe_Dalvik_Cache();\n",
		"\t\t\t\t\tret_val = PartitionManager.Wipe_Dalvik_Cache() ? 0 : 1;  // TWRP accesible\n",
	),
	(
		"\t\t\t\t\tPartitionManager.Factory_Reset();\n\t\t\t\t} else {",
		"\t\t\t\t\tret_val = PartitionManager.Factory_Reset() ? 0 : 1;  // TWRP accesible\n"
		'\t\t\t\t} else if (strcmp(value, "media") == 0 || strcmp(value, "internal") == 0) {\n'
		"\t\t\t\t\t// TWRP accesible: «Internal Storage» de la pantalla, que la CLI no ofrecía.\n"
		"\t\t\t\t\tret_val = PartitionManager.Wipe_Media_From_Data() ? 0 : 1;\n"
		"\t\t\t\t} else {",
	),
	(
		"\t\t\t\t\tPartitionManager.Format_Data();\n",
		"\t\t\t\t\tret_val = PartitionManager.Format_Data() ? 0 : 1;  // TWRP accesible\n",
	),
	(
		"\t\t\t\tif (PartitionManager.Mount_By_Path(mount, true))\n\t\t\t\t\tgui_msg(Msg(\"mounted=Mounted '{1}'\")(mount));\n",
		"\t\t\t\tif (PartitionManager.Mount_By_Path(mount, true))\n\t\t\t\t\tgui_msg(Msg(\"mounted=Mounted '{1}'\")(mount));\n\t\t\t\telse\n\t\t\t\t\tret_val = 1;  // TWRP accesible\n",
	),
	(
		"\t\t\t\tif (PartitionManager.UnMount_By_Path(mount, true))\n\t\t\t\t\tgui_msg(Msg(\"unmounted=Unounted '{1}'\")(mount));\n",
		"\t\t\t\tif (PartitionManager.UnMount_By_Path(mount, true))\n\t\t\t\t\tgui_msg(Msg(\"unmounted=Unounted '{1}'\")(mount));\n\t\t\t\telse\n\t\t\t\t\tret_val = 1;  // TWRP accesible\n",
	),
	(
		"\t\t\t\t\tTWFunc::Exec_Cmd(value);\n",
		"\t\t\t\t\tret_val = TWFunc::Exec_Cmd(value) == 0 ? 0 : 1;  // TWRP accesible\n",
	),
	(
		"void OpenRecoveryScript::Run_CLI_Command(const char* command) {\n\tstring tmp = command;",
		"int OpenRecoveryScript::Run_CLI_Command(const char* command) {\n\tint rc = 0;  // TWRP accesible: resultado real que se devuelve al cliente\n\tstring tmp = command;",
	),
	(
		'\t\t\t\tLOGINFO("Unable to copy script file\\n");\n\t\t\t} else {\n\t\t\t\tOpenRecoveryScript::run_script_file();\n\t\t\t}',
		'\t\t\t\tLOGINFO("Unable to copy script file\\n");\n\t\t\t\trc = 2;\n\t\t\t} else {\n\t\t\t\trc = OpenRecoveryScript::run_script_file();\n\t\t\t}',
	),
	(
		"\t\t\tif (PartitionManager.Decrypt_Device(pass, atoi(userid.c_str())) == 0) {",
		"\t\t\trc = PartitionManager.Decrypt_Device(pass, atoi(userid.c_str())) == 0 ? 0 : 1;  // TWRP accesible\n\t\t\tif (rc == 0) {",
	),
	(
		"\t} else if (OpenRecoveryScript::Insert_ORS_Command(command)) {\n"
		"\t\tOpenRecoveryScript::run_script_file();\n"
		"\t}\n"
		"\n"
		"\t// let the GUI close the output fd and restart the command listener\n"
		"\tcall_after_cli_command();\n"
		'\tLOGINFO("Done reading ORS command from command line\\n");\n'
		"}",
		'\t} else if (cmd_str == "api") {\n'
		"\t\t// TWRP accesible: estado en una línea JSON para el instalador del PC.\n"
		"\t\tstring version, cifrado, descifrado;\n"
		"\t\tDataManager::GetValue(TW_VERSION_VAR, version);\n"
		"\t\tDataManager::GetValue(TW_IS_ENCRYPTED, cifrado);\n"
		"\t\tDataManager::GetValue(TW_IS_DECRYPTED, descifrado);\n"
		'\t\tgui_print("{\\"api\\":1,\\"version\\":\\"%s\\",\\"ranura\\":\\"%s\\",\\"cifrado\\":\\"%s\\",\\"descifrado\\":\\"%s\\"}\\n",\n'
		"\t\t\tversion.c_str(), PartitionManager.Get_Active_Slot_Display().c_str(), cifrado.c_str(), descifrado.c_str());\n"
		"\t} else if (OpenRecoveryScript::Insert_ORS_Command(command)) {\n"
		"\t\trc = OpenRecoveryScript::run_script_file();\n"
		"\t} else {\n"
		"\t\trc = 2;\n"
		"\t}\n"
		"\n"
		"\t// TWRP accesible: el cliente «twrp» devuelve este número como código de salida.\n"
		'\tgui_print("__TWRC__=%d\\n", rc);\n'
		"\t// let the GUI close the output fd and restart the command listener\n"
		"\tcall_after_cli_command();\n"
		'\tLOGINFO("Done reading ORS command from command line\\n");\n'
		"\treturn rc;\n"
		"}",
	),
]

CABECERA = [
	(
		"\tstatic void Run_CLI_Command(const char* command);",
		"\tstatic int Run_CLI_Command(const char* command);  // TWRP accesible: devuelve el resultado real",
	),
]

ACCION = [
	(
		'\toperation_start("TWRP CLI Command");\n\tif (simulate)\n\t\tsimulate_progress_bar();\n\telse\n\t\tOpenRecoveryScript::Run_CLI_Command(arg.c_str());\n\toperation_end(0);\n\treturn 0;\n}',
		'\tint op_status = 0;  // TWRP accesible\n\toperation_start("TWRP CLI Command");\n\tif (simulate)\n\t\tsimulate_progress_bar();\n\telse\n\t\top_status = OpenRecoveryScript::Run_CLI_Command(arg.c_str());  // TWRP accesible\n\toperation_end(op_status);\n\treturn 0;\n}',
	),
]

PARCHES = {
	"0001-orscmd-codigo-real-y-buferes-seguros.patch": {"orscmd/orscmd.cpp": ORSCMD},
	"0002-ors-resultados-reales-wipe-media-y-api.patch": {
		"openrecoveryscript.cpp": ORS,
		"openrecoveryscript.hpp": CABECERA,
		"gui/action.cpp": ACCION,
	},
}


def generar(clon: Path) -> int:
	DESTINO.mkdir(parents=True, exist_ok=True)
	errores = 0
	for nombre_parche, archivos in PARCHES.items():
		trozos = []
		for relativo, sustituciones in archivos.items():
			original = (clon / relativo).read_text(encoding="utf-8")
			modificado = original
			for antes, despues in sustituciones:
				if antes not in modificado:
					print(f"ERROR: {relativo}: no se encuentra el fragmento esperado:\n{antes[:160]!r}")
					errores += 1
					continue
				modificado = modificado.replace(antes, despues, 1)
			diferencias = difflib.unified_diff(original.splitlines(keepends=True), modificado.splitlines(keepends=True), fromfile=f"a/{relativo}", tofile=f"b/{relativo}")
			trozos.append("".join(diferencias))
		(DESTINO / nombre_parche).write_text("".join(trozos), encoding="utf-8", newline="\n")
		print(f"Escrito {nombre_parche}")
	return 1 if errores else 0


if __name__ == "__main__":
	if len(sys.argv) != 2:
		print(__doc__)
		sys.exit(2)
	sys.exit(generar(Path(sys.argv[1])))
