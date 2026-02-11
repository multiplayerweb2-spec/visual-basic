#!/usr/bin/env python3
"""Ferramenta CLI para planejar migrações de contas de Active Directory.

O utilitário não executa mudanças diretamente no AD.
Ele valida um CSV de entrada e gera um script PowerShell com os comandos de migração.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import pathlib
import sys
from typing import Iterable

REQUIRED_COLUMNS = ("samAccountName", "targetOU")


@dataclasses.dataclass(frozen=True)
class MigrationRecord:
    sam_account_name: str
    target_ou: str
    new_upn: str | None = None
    new_display_name: str | None = None
    enabled: bool = True


def parse_bool(raw: str | None, *, default: bool = True) -> bool:
    if raw is None or raw.strip() == "":
        return default

    normalized = raw.strip().lower()
    true_values = {"1", "true", "t", "yes", "y", "sim", "s"}
    false_values = {"0", "false", "f", "no", "n", "nao", "não"}

    if normalized in true_values:
        return True
    if normalized in false_values:
        return False
    raise ValueError(f"Valor booleano inválido: {raw!r}")


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def read_csv(path: pathlib.Path) -> list[MigrationRecord]:
    with path.open("r", encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise ValueError("CSV sem cabeçalho.")

        missing = [col for col in REQUIRED_COLUMNS if col not in reader.fieldnames]
        if missing:
            raise ValueError(
                f"Colunas obrigatórias ausentes no CSV: {', '.join(missing)}"
            )

        records: list[MigrationRecord] = []
        for index, row in enumerate(reader, start=2):
            sam = _clean(row.get("samAccountName"))
            target_ou = _clean(row.get("targetOU"))
            if not sam or not target_ou:
                raise ValueError(
                    f"Linha {index}: samAccountName e targetOU são obrigatórios."
                )

            try:
                enabled = parse_bool(row.get("enabled"), default=True)
            except ValueError as exc:
                raise ValueError(f"Linha {index}: {exc}") from exc

            records.append(
                MigrationRecord(
                    sam_account_name=sam,
                    target_ou=target_ou,
                    new_upn=_clean(row.get("newUPN")),
                    new_display_name=_clean(row.get("newDisplayName")),
                    enabled=enabled,
                )
            )

    if not records:
        raise ValueError("CSV não possui registros de migração.")

    return records


def _ps_escape(value: str) -> str:
    return value.replace("'", "''")


def build_powershell_script(
    records: Iterable[MigrationRecord],
    *,
    source_domain: str,
    target_domain: str,
) -> str:
    lines = [
        "<#",
        "Script gerado automaticamente por ad_migrator.py",
        "Pré-requisitos:",
        "  - Executar em host com módulo ActiveDirectory",
        "  - Conectividade com domínio de origem e destino",
        "  - Credenciais com permissão de leitura na origem e escrita no destino",
        "#>",
        "",
        "$ErrorActionPreference = 'Stop'",
        "$sourceServer = '{}'".format(_ps_escape(source_domain)),
        "$targetServer = '{}'".format(_ps_escape(target_domain)),
        "",
        "$sourceCred = Get-Credential -Message 'Credencial do domínio de ORIGEM'",
        "$targetCred = Get-Credential -Message 'Credencial do domínio de DESTINO'",
        "",
    ]

    for rec in records:
        lines.extend(
            [
                "# Migração de {}".format(rec.sam_account_name),
                "$user = Get-ADUser -Server $sourceServer -Credential $sourceCred "
                "-Identity '{}' -Properties GivenName,Surname,DisplayName,Mail".format(
                    _ps_escape(rec.sam_account_name)
                ),
                "if (-not $user) {{ throw 'Usuário não encontrado: {}' }}".format(
                    _ps_escape(rec.sam_account_name)
                ),
                "$newUserParams = @{",
                "  SamAccountName = '{}'".format(_ps_escape(rec.sam_account_name)),
                "  Name = $user.Name",
                "  GivenName = $user.GivenName",
                "  Surname = $user.Surname",
                (
                    "  DisplayName = '{}'".format(_ps_escape(rec.new_display_name))
                    if rec.new_display_name
                    else "  DisplayName = $user.DisplayName"
                ),
                "  Path = '{}'".format(_ps_escape(rec.target_ou)),
                "  Enabled = ${}".format(str(rec.enabled).lower()),
                "  Server = $targetServer",
                "  Credential = $targetCred",
                "}",
            ]
        )
        if rec.new_upn:
            lines.append("$newUserParams['UserPrincipalName'] = '{}'".format(_ps_escape(rec.new_upn)))
        else:
            lines.append("$newUserParams['UserPrincipalName'] = $user.UserPrincipalName")

        lines.extend(
            [
                "if (-not (Get-ADUser -Server $targetServer -Credential $targetCred -Filter \"SamAccountName -eq '{}'\" -ErrorAction SilentlyContinue)) {{".format(
                    _ps_escape(rec.sam_account_name)
                ),
                "  New-ADUser @newUserParams",
                "  Write-Host 'Usuário criado: {}' -ForegroundColor Green".format(
                    _ps_escape(rec.sam_account_name)
                ),
                "} else {",
                "  Write-Host 'Usuário já existe no destino: {}' -ForegroundColor Yellow".format(
                    _ps_escape(rec.sam_account_name)
                ),
                "}",
                "",
            ]
        )

    lines.append("Write-Host 'Migração finalizada.' -ForegroundColor Cyan")
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Valida um CSV de migração de AD e gera um script PowerShell para criar "
            "usuários no domínio de destino."
        )
    )
    parser.add_argument("--input", required=True, type=pathlib.Path, help="CSV com usuários")
    parser.add_argument(
        "--source-domain",
        required=True,
        help="Servidor/FQDN do domínio de origem (ex.: dc01.origem.local)",
    )
    parser.add_argument(
        "--target-domain",
        required=True,
        help="Servidor/FQDN do domínio de destino (ex.: dc01.destino.local)",
    )
    parser.add_argument(
        "--output",
        required=True,
        type=pathlib.Path,
        help="Arquivo .ps1 de saída",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        records = read_csv(args.input)
    except ValueError as exc:
        print(f"Erro de validação: {exc}", file=sys.stderr)
        return 2

    script = build_powershell_script(
        records,
        source_domain=args.source_domain,
        target_domain=args.target_domain,
    )

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(script, encoding="utf-8")

    print(f"Script gerado com sucesso: {args.output}")
    print(f"Registros processados: {len(records)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
