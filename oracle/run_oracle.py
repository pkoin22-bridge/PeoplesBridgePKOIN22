import argparse
import json
import os
import time
import math
import platform
import shutil
import struct
import subprocess
import tempfile
import wave
from alarm import is_alarm_sound_enabled, play_system_alarm, start_persistent_alarm, stop_persistent_alarm
from web3 import Web3
from auto_discover import find_bastyon_cookie
from bastyon_client import BastyonRPC, make_leaf, build_merkle_tree, required_confirmations

ABI_PATH = os.path.expanduser("~/pkoin22-bridge/out/PeoplesBridgePKOIN22.sol/PeoplesBridgePKOIN22.json")
STATE_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")

def load_oracle_state() -> dict:
    try:
        if os.path.exists(STATE_PATH):
            with open(STATE_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def save_oracle_state(bastyon_h: int, op_block: int):
    try:
        tmp = STATE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"last_bastyon_height": int(bastyon_h), "last_op_block": int(op_block)}, f)
        os.replace(tmp, STATE_PATH)
    except Exception:
        pass


def is_alarm_sound_enabled() -> bool:
    env_val = os.environ.get("ALARM_SOUND_ENABLED", "").strip().lower()
    if env_val in ("0", "false", "no", "off"):
        return False
    if env_val in ("1", "true", "yes", "on"):
        return True
    cfg_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "config.env")
    try:
        if os.path.exists(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("ALARM_SOUND_ENABLED="):
                        val = line.split("=", 1)[1].strip().strip('"').strip("'").lower()
                        return val not in ("0", "false", "no", "off")
    except Exception:
        pass
    return True

def play_system_alarm(is_emergency: bool = True):
    if not is_alarm_sound_enabled():
        return
    try:
        sys_name = platform.system().lower()
        if sys_name == "windows":
            import winsound
            seq = [(880, 220), (620, 220), (880, 220), (620, 280)] if is_emergency else [(523, 160), (659, 160), (784, 240)]
            for freq, dur in seq:
                winsound.Beep(freq, dur)
            return

        sample_rate = 22050
        tones = [(880, 0.22), (620, 0.22), (880, 0.22), (620, 0.28)] if is_emergency else [(523.25, 0.16), (659.25, 0.16), (783.99, 0.24)]
        frames = bytearray()
        for freq, dur in tones:
            n_samples = int(sample_rate * dur)
            for i in range(n_samples):
                env = min(1.0, i / 400.0, (n_samples - i) / 400.0)
                val = int(16000 * env * math.sin(2.0 * math.pi * freq * i / sample_rate))
                frames.extend(struct.pack("<h", val))

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            wav_path = tf.name
        with wave.open(wav_path, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(bytes(frames))

        if shutil.which("notify-send"):
            subprocess.Popen([
                "notify-send", "-u", "critical",
                "🚨 PKOIN22 BRIDGE ALARM" if is_emergency else "▶ PKOIN22 BRIDGE RESUME",
                "Открыто экстренное голосование Оракулов в сети Optimism!"
            ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        for player in ("paplay", "pw-play", "aplay", "afplay"):
            if shutil.which(player):
                subprocess.Popen([player, wav_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return
        print("\a", end="", flush=True)
    except Exception:
        pass

def load_bridge_abi():
    with open(ABI_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["abi"]

def run_dry_test(bastyon: BastyonRPC, lock_addrs: str, test_height: int):
    vaults = bastyon.parse_vault_list(lock_addrs)
    print(f"=== DRY-RUN ПРОВЕРКА СВЯЗИ С НОДОЙ BASTYON ({bastyon.url}) ===")
    tip = bastyon.call("getblockcount")
    print(f"Текущая высота цепи Bastyon: {tip} | Финализированная (tip - 6): {tip - 6}")
    print(f"Активных Z-шлюзов («сообщающихся сосудов»): {len(vaults)}")
    if vaults:
        best_in = bastyon.pick_deposit_vault(vaults)
        print(f"Рекомендуемый приёмный Z-шлюз (мин. баланс): {best_in}")

    height = test_height if test_height > 0 else (tip - 6)
    deposits = bastyon.extract_deposits(height, vaults)
    print(f"Блок #{height}: найдено депозитов в мост = {len(deposits)}")

    sample_tx_le = bytes.fromhex("11" * 32)
    sample_leaf = make_leaf(sample_tx_le, "0x000000000000000000000000000000000000dEaD", 1000 * 10**18)
    root, _ = build_merkle_tree([sample_leaf])
    print(f"Тестовый Merkle Root (double SHA-256, LE): 0x{root.hex()}")
    print("=== DRY-RUN ЗАВЕРШЁН УСПЕШНО ===")

def run_daemon(
    bastyon: BastyonRPC,
    op_rpc: str,
    bridge_addr: str,
    priv_key: str,
    lock_addrs: str,
    redeem_script: str,
    bastyon_wif: str,
):
    vaults = bastyon.parse_vault_list(lock_addrs)
    w3 = Web3(Web3.HTTPProvider(op_rpc))
    account = w3.eth.account.from_key(priv_key)
    bridge = w3.eth.contract(address=Web3.to_checksum_address(bridge_addr), abi=load_bridge_abi())

    saved_state = load_oracle_state()
    tip_init = bastyon.call("getblockcount")
    last_bastyon_height = max(saved_state.get("last_bastyon_height", 0), max(0, tip_init - 60))
    last_op_block = saved_state.get("last_op_block") or w3.eth.block_number
    last_stale_check = 0
    submitted_txids = set()
    print(f"[START] Валидатор EVM={account.address} запущен | Шлюзов={len(vaults)} | Bastyon=#{tip_init} | OP=#{last_op_block}")

    while True:
        try:
            # 1. Входящий поток: Bastyon -> Optimism с динамическими подтверждениями (6 / 22 / 60 блоков)
            tip_bastyon = bastyon.call("getblockcount")
            scan_from = max(last_bastyon_height + 1, tip_bastyon - 60)
            scan_to = tip_bastyon - 6
            for target in range(scan_from, scan_to + 1):
                confs = tip_bastyon - target + 1
                for orp in bastyon.extract_orphan_deposits(target, vaults):
                    print(f"[ORPHAN-WARN #{target}] Депозит {orp['txid_be']} ({orp['amount_satoshi']/1e8:.8f} PKOIN -> {orp['vault_address']}) без валидного OP_RETURN (требуется возврат)")
                deposits = bastyon.extract_deposits(target, vaults)
                if deposits:
                    leaves = [make_leaf(d["txid_le"], d["recipient"], d["amount_wei"]) for d in deposits]
                    _, proofs = build_merkle_tree(leaves)
                    round_id = target // 100

                    for idx, dep in enumerate(deposits):
                        txid_be = dep["txid_be"]
                        if txid_be in submitted_txids:
                            continue
                        need_confs = required_confirmations(dep["amount_satoshi"])
                        if confs < need_confs:
                            print(f"[Bastyon #{target}] Депозит {txid_be[:12]}... ожидает глубину {confs}/{need_confs} блоков")
                            continue
                        tx = bridge.functions.processBridgeTransfer(
                            dep["txid_le"], target, idx, proofs[idx],
                            dep["recipient"], dep["amount_wei"], round_id
                        ).build_transaction({
                            "from": account.address,
                            "nonce": w3.eth.get_transaction_count(account.address),
                            "gas": 350_000,
                            "maxFeePerGas": w3.to_wei("0.1", "gwei"),
                            "maxPriorityFeePerGas": w3.to_wei("0.001", "gwei"),
                        })
                        signed = account.sign_transaction(tx)
                        tx_hash = w3.eth.send_raw_transaction(signed.raw_transaction)
                        submitted_txids.add(txid_be)
                        print(f"[Bastyon #{target}] ({confs}/{need_confs} confs) Депозит в {dep.get('vault_address', '?')[:10]}... | Голос за {txid_be} отправлен: {tx_hash.hex()}")

                if confs >= 60:
                    last_bastyon_height = max(last_bastyon_height, target)

            # 2. Периодический аудит зависших UTXO (рубежи CSV 7 / 22 / 44 дня)
            if scan_to - last_stale_check >= 100:
                last_stale_check = scan_to
                stale = bastyon.find_stale_utxos(vaults, bastyon.CSV_STAGE2_BLOCKS)
                for u in stale:
                    confs = int(u.get("confirmations", 0))
                    stage = "44d Pre-Signed Recovery TX" if confs >= bastyon.CSV_RECOVERY_TX_BLOCKS else ("22d Stage-3 CSV" if confs >= bastyon.CSV_STAGE3_BLOCKS else "7d Stage-2 CSV")
                    print(f"[VAULT-WATCH] Обнаружен нетронутый UTXO {u.get('txid','')[:12]}... ({u.get('amount')} PKOIN, {confs} блоков) -> доступен рубеж: {stage}")

            # 3. Исходящий поток: Optimism -> Bastyon (выбор наиболее полного Z-шлюза)
            current_op_block = w3.eth.block_number
            if current_op_block > last_op_block:
                events = bridge.events.ReleaseRequested().get_logs(
                    from_block=last_op_block + 1, to_block=current_op_block
                )
                for ev in events:
                    args = ev["args"]
                    amount_pkoin = args["amount"] / 10**18
                    source_vault = bastyon.pick_withdrawal_vault(vaults, amount_pkoin)
                    print(
                        f"[OP #{ev['blockNumber']}] ЗАПРОС ВЫВОДА nonce={args['nonce']}: "
                        f"{amount_pkoin:.8f} PKOIN -> {args['bastyonAddress']} (шлюз: {source_vault})"
                    )
                    if redeem_script and bastyon_wif and source_vault:
                        res = bastyon.build_and_sign_release_tx(
                            nonce=args["nonce"],
                            to_address=args["bastyonAddress"],
                            amount_pkoin=amount_pkoin,
                            vault_address=source_vault,
                            redeem_script_hex=redeem_script,
                            oracle_wif_key=bastyon_wif,
                        )
                        print(f"   -> Подписана часть мультисига (complete={res['complete']}): {res['signed_hex'][:64]}...")


                # Мониторинг экстренных голосований об остановке / возобновлении моста
                try:
                    p_events = bridge.events.PauseProposalSubmitted().get_logs(
                        from_block=last_op_block + 1, to_block=current_op_block
                    )
                    for pev in p_events:
                        pargs = pev["args"]
                        is_stop = bool(pargs["pauseAction"])
                        act_lbl = "ЭКСТРЕННАЯ ОСТАНОВКА МОСТА" if is_stop else "ВОЗОБНОВЛЕНИЕ РАБОТЫ МОСТА"
                        print(
                            f"[ALARM 🚨 OP #{pev['blockNumber']}] {act_lbl} (предложение #{pargs['propId']}) | "
                            f"Инициатор: {pargs['proposer']} | Причина: {pargs['reason']}"
                        )
                        if is_stop:
                            start_persistent_alarm(reason=f"Предложение #{pargs['propId']}: {pargs['reason']}", prop_id=int(pargs["propId"]))
                        else:
                            stop_persistent_alarm()
                            play_system_alarm(is_emergency=False)
                except Exception as pe:
                    print(f"[WARN] Ошибка проверки событий паузы: {pe}")

                last_op_block = current_op_block
            save_oracle_state(last_bastyon_height, last_op_block)

        except Exception as e:
            print(f"[WARN] Ошибка итерации демона: {e}")

        time.sleep(10)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PKOIN22 Sidecar Oracle")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--bastyon-url", default="http://127.0.0.1:37071")
    parser.add_argument("--cookie-path", default="")
    parser.add_argument("--bastyon-user", default="")
    parser.add_argument("--bastyon-pass", default="")
    parser.add_argument("--lock-address", default="ZBridgeLockAddressPlaceholder111111")
    parser.add_argument("--lock-addresses", default="")
    parser.add_argument("--redeem-script", default="")
    parser.add_argument("--bastyon-wif", default="")
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--op-url", default="http://127.0.0.1:8545")
    parser.add_argument("--bridge-address", default="0x0000000000000000000000000000000000000000")
    parser.add_argument("--priv-key", default="")
    args = parser.parse_args()

    effective_vaults = args.lock_addresses.strip() or args.lock_address.strip()
    rpc = BastyonRPC(args.bastyon_url, args.bastyon_user, args.bastyon_pass, find_bastyon_cookie(args.cookie_path))
    if args.dry_run:
        run_dry_test(rpc, effective_vaults, args.height)
    else:
        run_daemon(rpc, args.op_url, args.bridge_address, args.priv_key, effective_vaults, args.redeem_script, args.bastyon_wif)
