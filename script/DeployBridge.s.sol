// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "forge-std/Script.sol";
import "../src/PeoplesBridgePKOIN22.sol";
import "../src/NoWithdrawLiquidityVault.sol";

contract DeployBridge is Script {
    function run() external {
        uint256 deployerPrivateKey = vm.envUint("DEPLOYER_PRIVATE_KEY");
        address oracleMirror = vm.envAddress("ORACLE_MIRROR_ADDRESS");
        address feeCollector = vm.envAddress("FEE_COLLECTOR_ADDRESS");
        bytes32 bastyonGenesisHash = vm.envBytes32("BASTYON_GENESIS_HASH");
        address positionManager = vm.envAddress("UNISWAP_V3_POSITION_MANAGER");

        vm.startBroadcast(deployerPrivateKey);

        // 1. Деплой основного контракта моста и токена wPKOIN
        PeoplesBridgePKOIN22 bridge = new PeoplesBridgePKOIN22(
            oracleMirror,
            feeCollector,
            bastyonGenesisHash
        );
        console.log("PeoplesBridgePKOIN22 (wPKOIN) deployed at:", address(bridge));

        // 2. Деплой вечного неизменяемого сейфа ликвидности Uniswap V3
        NoWithdrawLiquidityVault vault = new NoWithdrawLiquidityVault(
            positionManager,
            address(bridge),
            feeCollector
        );
        console.log("NoWithdrawLiquidityVault deployed at:", address(vault));

        vm.stopBroadcast();
    }
}
