import argparse
import json
import os
import time
from web3 import Web3
from auto_discover import find_bastyon_cookie
from bastyon_client import BastyonRPC, make_leaf, build_merkle_tree

ABI_PATH = os.path.expanduser("~/pkoin22-bridge/out/PeopleBridgePKOIN22.sol/PeopleBridgePKOIN22.json")

def load_bridge_abi():
    with open(ABI_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["abi"]

def run_dry_test(bastyon: BastyonRPC, lock_addr: str, test_height: int):
    print(f"=== DRY-RUN ПРОВЕРКА СВЯЗИ С НОДОЙ BASTYON ({bastyon.url}) ===")
    tip = bastyon.call("getblockcount")
    print(f"Текущая высота цепи Bastyon: {tip} | Финализированная (tip - 6): {tip - 6}")

    height = test_height if test_height > 0 else (tip - 6)
    deposits = bastyon.extract_deposits(height, lock_addr)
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
    lock_addr: str,
    redeem_script: str,
    bastyon_wif: str,
):
    w3 = Web3(Web3.HTTPProvider(op_rpc))
    account = w3.eth.account.from_key(priv_key)
    bridge = w3.eth.contract(address=Web3.to_checksum_address(bridge_addr), abi=load_bridge_abi())

    last_bastyon_height = bastyon.call("getblockcount") - 6
    last_op_block = w3.eth.block_number
    print(f"[START] Валидатор EVM={account.address} запущен | Bastyon=#{last_bastyon_height} | OP=#{last_op_block}")

    while True:
        try:
            # 1. Входящий поток: Bastyon -> Optimism
            finalized_bastyon = bastyon.call("getblockcount") - 6
            while last_bastyon_height < finalized_bastyon:
                target = last_bastyon_height + 1
                deposits = bastyon.extract_deposits(target, lock_addr)
                if deposits:
                    leaves = [make_leaf(d["txid_le"], d["recipient"], d["amount_wei"]) for d in deposits]
                    _, proofs = build_merkle_tree(leaves)
                    round_id = target // 100

                    for idx, dep in enumerate(deposits):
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
                        print(f"[Bastyon #{target}] Голос за {dep['txid_be']} отправлен: {tx_hash.hex()}")

                last_bastyon_height = target

            # 2. Исходящий поток: Optimism -> Bastyon (обработка ReleaseRequested)
            current_op_block = w3.eth.block_number
            if current_op_block > last_op_block:
                events = bridge.events.ReleaseRequested().get_logs(
                    from_block=last_op_block + 1, to_block=current_op_block
                )
                for ev in events:
                    args = ev["args"]
                    amount_pkoin = args["amount"] / 10**18
                    print(
                        f"[OP #{ev['blockNumber']}] ЗАПРОС ВЫВОДА nonce={args['nonce']}: "
                        f"{amount_pkoin:.8f} PKOIN -> {args['bastyonAddress']}"
                    )
                    if redeem_script and bastyon_wif:
                        res = bastyon.build_and_sign_release_tx(
                            nonce=args["nonce"],
                            to_address=args["bastyonAddress"],
                            amount_pkoin=amount_pkoin,
                            vault_address=lock_addr,
                            redeem_script_hex=redeem_script,
                            oracle_wif_key=bastyon_wif,
                        )
                        print(f"   -> Подписана часть мультисига (complete={res['complete']}): {res['signed_hex'][:64]}...")

                last_op_block = current_op_block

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
    parser.add_argument("--redeem-script", default="")
    parser.add_argument("--bastyon-wif", default="")
    parser.add_argument("--height", type=int, default=0)
    parser.add_argument("--op-url", default="http://127.0.0.1:8545")
    parser.add_argument("--bridge-address", default="0x0000000000000000000000000000000000000000")
    parser.add_argument("--priv-key", default="")
    args = parser.parse_args()

    rpc = BastyonRPC(args.bastyon_url, args.bastyon_user, args.bastyon_pass, find_bastyon_cookie(args.cookie_path))
    if args.dry_run:
        run_dry_test(rpc, args.lock_address, args.height)
    else:
        run_daemon(rpc, args.op_url, args.bridge_address, args.priv_key, args.lock_address, args.redeem_script, args.bastyon_wif)
