import hashlib
from decimal import Decimal, ROUND_HALF_UP
import os
import requests
from web3 import Web3

BRIDGE_MAGIC_HEX = "504b3232"  # ASCII "PK22"

def pkoin_to_satoshi(val) -> int:
    return int((Decimal(str(val)) * Decimal(10**8)).to_integral_value(rounding=ROUND_HALF_UP))

def required_confirmations(amount_satoshi: int) -> int:
    pkoin = Decimal(amount_satoshi) / Decimal(10**8)
    if pkoin > Decimal(50000):
        return 60
    if pkoin >= Decimal(1000):
        return 22
    return 6

def parse_opreturn_evm(hex_payload: str):
    hp = (hex_payload or "").strip().lower()
    if hp.startswith(BRIDGE_MAGIC_HEX) and len(hp) == 48:
        cand = "0x" + hp[8:]
        if Web3.is_address(cand):
            return Web3.to_checksum_address(cand)
    try:
        txt = bytes.fromhex(hp).decode("utf-8").strip()
        if txt.lower().startswith("pk22:0x") and len(txt) == 47:
            cand = txt[5:]
            if Web3.is_address(cand):
                return Web3.to_checksum_address(cand)
    except Exception:
        pass
    return None

def double_sha256(data: bytes) -> bytes:
    return hashlib.sha256(hashlib.sha256(data).digest()).digest()

def txid_be_to_le(txid_hex_be: str) -> bytes:
    return bytes.fromhex(txid_hex_be)[::-1]

def make_leaf(txid_le: bytes, recipient_evm: str, amount_wei: int) -> bytes:
    addr_bytes = bytes.fromhex(Web3.to_checksum_address(recipient_evm)[2:])
    packed = txid_le + addr_bytes + amount_wei.to_bytes(32, "big")
    return double_sha256(packed)

def build_merkle_tree(leaves: list[bytes]) -> tuple[bytes, list[list[bytes]]]:
    if not leaves:
        return b"\x00" * 32, []

    proofs = [[] for _ in range(len(leaves))]
    indices = list(range(len(leaves)))
    level = leaves[:]

    while len(level) > 1:
        if len(level) % 2 == 1:
            level.append(level[-1])

        next_level = []
        for i in range(0, len(level), 2):
            left, right = level[i], level[i + 1]
            next_level.append(double_sha256(left + right))

            for leaf_idx, pos in enumerate(indices):
                if pos == i:
                    proofs[leaf_idx].append(right)
                elif pos == i + 1:
                    proofs[leaf_idx].append(left)

        indices = [pos // 2 for pos in indices]
        level = next_level

    return level[0], proofs

class BastyonRPC:
    def __init__(self, url: str, user: str = "", password: str = "", cookie_path: str = ""):
        self.url = url
        self.user = user
        self.password = password
        self.cookie_path = cookie_path

    def _get_auth(self) -> tuple[str, str]:
        if self.cookie_path and os.path.exists(self.cookie_path):
            with open(self.cookie_path, "r", encoding="utf-8") as f:
                raw = f.read().strip()
                if ":" in raw:
                    u, p = raw.split(":", 1)
                    return u, p
        return self.user, self.password

    def call(self, method: str, params: list = None):
        payload = {"jsonrpc": "1.0", "id": "pk22", "method": method, "params": params or []}
        r = requests.post(self.url, json=payload, auth=self._get_auth(), timeout=15)
        r.raise_for_status()
        data = r.json()
        if data.get("error"):
            raise RuntimeError(f"Bastyon RPC [{method}] error: {data['error']}")
        return data["result"]

    CSV_STAGE2_BLOCKS = 10080      # 7 дней (вторая случайная группа 11/15)
    CSV_STAGE3_BLOCKS = 31680      # 22 дня (третья случайная группа 11/15)
    CSV_RECOVERY_TX_BLOCKS = 63360 # 44 дня (Pre-Signed Recovery TX)

    @staticmethod
    def parse_vault_list(lock_addresses: str | list[str]) -> list[str]:
        if isinstance(lock_addresses, (list, tuple, set)):
            items = [str(x).strip() for x in lock_addresses if str(x).strip()]
        else:
            items = [x.strip() for x in str(lock_addresses).split(",") if x.strip()]
        seen, out = set(), []
        for a in items:
            if a not in seen:
                seen.add(a); out.append(a)
        return out

    def get_vault_balances(self, vault_addresses: str | list[str]) -> dict[str, float]:
        vaults = self.parse_vault_list(vault_addresses)
        balances = {v: 0.0 for v in vaults}
        if not vaults:
            return balances
        try:
            utxos = self.call("listunspent", [1, 9999999, vaults])
            for u in utxos:
                addr = u.get("address", "")
                if addr in balances:
                    balances[addr] = round(balances[addr] + float(u.get("amount", 0.0)), 8)
        except Exception:
            pass
        return balances

    def pick_deposit_vault(self, vault_addresses: str | list[str]) -> str:
        vaults = self.parse_vault_list(vault_addresses)
        if not vaults:
            return ""
        if len(vaults) == 1:
            return vaults[0]
        bals = self.get_vault_balances(vaults)
        return min(vaults, key=lambda v: (bals.get(v, 0.0), vaults.index(v)))

    def pick_withdrawal_vault(self, vault_addresses: str | list[str], amount_pkoin: float = 0.0) -> str:
        vaults = self.parse_vault_list(vault_addresses)
        if not vaults:
            return ""
        if len(vaults) == 1:
            return vaults[0]
        bals = self.get_vault_balances(vaults)
        eligible = [v for v in vaults if bals.get(v, 0.0) >= amount_pkoin] or vaults
        return max(eligible, key=lambda v: (bals.get(v, 0.0), -vaults.index(v)))

    def find_stale_utxos(self, vault_addresses: str | list[str], min_confirmations: int = CSV_STAGE2_BLOCKS) -> list[dict]:
        vaults = [v for v in self.parse_vault_list(vault_addresses) if v and "Placeholder" not in v]
        if not vaults:
            return []
        try:
            utxos = self.call("listunspent", [min_confirmations, 9999999, vaults])
            return sorted(utxos, key=lambda u: (-int(u.get("confirmations", 0)), u.get("txid", "")))
        except Exception:
            return []

    def extract_orphan_deposits(self, block_height: int, lock_address: str | list[str]) -> list[dict]:
        vault_set = set(self.parse_vault_list(lock_address))
        bhash = self.call("getblockhash", [block_height])
        block = self.call("getblock", [bhash, 2])
        orphans = []
        for tx in block.get("tx", []):
            if tx.get("coinbase") or tx.get("coinstake"):
                continue
            amount_satoshi = 0
            matched_vault = ""
            valid_payload = False
            for vout in tx.get("vout", []):
                spk = vout.get("scriptPubKey", {})
                addrs = spk.get("addresses", [])
                hit = next((a for a in addrs if a in vault_set), None)
                if hit:
                    matched_vault = hit
                    amount_satoshi += pkoin_to_satoshi(vout["value"])
                asm = spk.get("asm", "")
                if asm.startswith("OP_RETURN "):
                    parts = asm.split(" ")
                    if len(parts) >= 2 and parts[1].lower().startswith(BRIDGE_MAGIC_HEX) and len(parts[1]) == 48:
                        valid_payload = True
            if amount_satoshi > 0 and not valid_payload:
                orphans.append({"txid_be": tx["txid"], "vault_address": matched_vault, "amount_satoshi": amount_satoshi})
        return orphans

    def extract_deposits(self, block_height: int, lock_address: str | list[str]) -> list[dict]:
        vault_set = set(self.parse_vault_list(lock_address))
        bhash = self.call("getblockhash", [block_height])
        block = self.call("getblock", [bhash, 2])
        deposits = []

        for tx in block.get("tx", []):
            if tx.get("coinbase") or tx.get("coinstake"):
                continue

            amount_satoshi = 0
            recipient_evm = None
            matched_vault = ""

            for vout in tx.get("vout", []):
                spk = vout.get("scriptPubKey", {})
                addrs = spk.get("addresses", [])
                hit = next((a for a in addrs if a in vault_set), None)
                if hit:
                    matched_vault = hit
                    amount_satoshi += pkoin_to_satoshi(vout["value"])

                asm = spk.get("asm", "")
                if asm.startswith("OP_RETURN "):
                    parts = asm.split(" ")
                    if len(parts) >= 2:
                        hex_payload = parts[1].lower()
                        parsed_addr = parse_opreturn_evm(hex_payload)
                        if parsed_addr:
                            recipient_evm = parsed_addr

            if amount_satoshi > 0 and recipient_evm:
                deposits.append({
                    "txid_be": tx["txid"],
                    "txid_le": txid_be_to_le(tx["txid"]),
                    "recipient": recipient_evm,
                    "amount_wei": amount_satoshi * 10**10,
                })

        return deposits

    def build_and_sign_release_tx(
        self,
        nonce: int,
        to_address: str,
        amount_pkoin: float,
        vault_address: str,
        redeem_script_hex: str,
        oracle_wif_key: str,
        network_fee_pkoin: float = 0.001
    ) -> dict:
        """
        Детерминированная сборка и частичная мультисиг-подпись вывода PKOIN из сейфа.
        Все оракулы выбирают одинаковые UTXO (сортировка по txid, vout),
        поэтому получают идентичный сырой hex транзакции для объединения подписей.
        """
        vinfo = self.call("validateaddress", [to_address])
        if not isinstance(vinfo, dict) or not vinfo.get("isvalid"):
            raise ValueError(f"Невалидный адрес получателя Bastyon: {to_address}")
        utxos = self.call("listunspent", [12, 9999999, [vault_address]])
        utxos.sort(key=lambda u: (-int(u.get("confirmations", 0)), u["txid"], u["vout"]))

        target_sat = pkoin_to_satoshi(amount_pkoin)
        fee_sat = pkoin_to_satoshi(network_fee_pkoin)
        net_send_sat = target_sat - fee_sat
        if net_send_sat <= 0:
            raise ValueError(f"Сумма вывода {amount_pkoin} меньше комиссии сети {network_fee_pkoin}")

        selected = []
        total_in_sat = 0
        for u in utxos:
            selected.append(u)
            total_in_sat += pkoin_to_satoshi(u["amount"])
            if total_in_sat >= target_sat:
                break

        if total_in_sat < target_sat:
            raise RuntimeError(f"Недостаточно средств в сейфе {vault_address}: есть {total_in_sat/1e8}, нужно {amount_pkoin}")

        inputs = [{"txid": u["txid"], "vout": u["vout"]} for u in selected]
        outputs = [{to_address: round(net_send_sat / 10**8, 8)}]

        change_sat = total_in_sat - target_sat
        if change_sat > 546:  # выше порога пыли (dust)
            outputs.append({vault_address: round(change_sat / 10**8, 8)})

        # Добавляем OP_RETURN с nonce вывода для защиты от повторов (replay protection)
        nonce_hex = f"504b3232{nonce:016x}"
        outputs.append({"data": nonce_hex})

        raw_tx = self.call("createrawtransaction", [inputs, outputs])

        prevtxs = [
            {
                "txid": u["txid"],
                "vout": u["vout"],
                "scriptPubKey": u["scriptPubKey"],
                "redeemScript": redeem_script_hex,
                "amount": u["amount"],
            }
            for u in selected
        ]

        signed = self.call("signrawtransactionwithkey", [raw_tx, [oracle_wif_key], prevtxs])
        return {
            "nonce": nonce,
            "raw_tx": raw_tx,
            "signed_hex": signed["hex"],
            "complete": signed["complete"],
        }
