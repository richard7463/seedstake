// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {Test} from "forge-std/Test.sol";
import {CreditVault} from "../src/CreditVault.sol";
import {InferenceRegistry} from "../src/InferenceRegistry.sol";
import {MockUSD} from "../src/MockUSD.sol";
import {SeedstakeForwarder} from "../src/SeedstakeForwarder.sol";
import {ERC2771Forwarder} from "@openzeppelin/contracts/metatx/ERC2771Forwarder.sol";

/// Vectors produced by py/seedstake/blind.py (key 7, domain 0x5eed..., chain id 31337): the contract must accept
/// exactly what the Python client and issuer produce.
contract CreditVaultTest is Test {
    bytes constant N =
        hex"a7f997f4b85a2bb44b88da62fcc2b2ceed797df32cdde684a0875474dd33c27bbd9fe2416d19f4ab4de71bb43d90fdb854e3f10a7f3443b6733080b03ac7bc4ba1acf6f0a8e0af9ce9c217c975ce0f9887dc47c4a0346d0bcb3c0249633423527af378451c2defbf8a5c4863bf6315881a18034c4eabbfa2216fc10685b8e05c11162f7f74163edbfa102e06d42af099150e58198f118353cb6808fde8003c74d4fda2624dcaa06cfe0942203f3572d32442d89925f88149d8bac2a32ba436fb328a75f65b2c76a214e39c8dba8f478466bbbcdf65e548f53574dec99d1068a8258be2b7c316b459ac2c60da849ba462202d968e49dd47de0b8ef5f91222b869";
    bytes32 constant S0 = 0x0b95c73bab0d6d32df0749899956c3665aff7a670016f48b5976a78d0d8255d1;
    bytes constant G0 =
        hex"4e589c0a1959449d3b16bf3ac7649e38210508e974b1fefeb6181b1d1ed5dd7672177f1da36911849fdbf8b5d518349379510fb9f21e807219f0fddbe008dfda47163200753f54a94a838124f2130706378a99a37793fa40d3ba9e43b9b7c50ede77a0dcd285705ca29ab48cfdf08ee7862a50e0956c481101a3142353ff7cb809ef1b10c0958f78921603664335c409a67e3ac16e1886321a88fdcf464530ab846837ed311f36ebb44136ef11645cfded50d7b2af09af260c8631fe7ff8f9bc694d70eb420ddb5aab7fe87eea123c71a75e0eea107a70367cee5653a6ba2ae6fd792e6800ca23563dcc791f484beac067cc1d147afd01c20539222b2bb900d5";
    bytes32 constant S1 = 0xd0cd55967b00d68857b0d84636ad5365b6a36a32280fbe025419082bc89bf4c4;
    bytes constant G1 =
        hex"8cef24335b70ea3228111ec460af4663864575af9b5b7a210288122f7420d73a098c62bd3fe2d1aeca71ed508b185c57e9d87643fb34b37845afa947cf1371d0f036437da83242c3e3ae8cdb4333d1cc8c6b4492ab55cb70c3aaab6a283514cc7301a10c35d6bc2727d1a04b5233271b8947c78e975bd19551a9bca13fc86a368e3c97df5def12ebca85feab4b1da2a02b0030d58122fd99b4faea25f4ccd2abcec551363659c0b6ab318d75e9b2042e6bb5db5d967f5794546acca5a0ab7fe965772b61523b605f7cbef73fcc14931dba1e80e3cf4d1b3f75012df36c53a53e032d656af742bcc91438b9f91a4f0298d243848a84ca4e3413375380722db165";
    bytes32 constant S2 = 0x323dcebc794e9aa3728f1e63bef515583282e983d8f53a1738b2b907d00f9266;
    bytes constant G2 =
        hex"989fba81122347b5a9b7b267f880edd7b5e032969aa8c2b9ab65dd4a02a1e8b64afff58284e2c7cd3cd58539f9385c7f3806cd7d0c9c58d94a75d297cefffbe1031edfa9f31c9cb2306a087f385980323e0e887ec5f766662192023275c6aae2b691e0970724ea8825ffb70d1fc9d9bcf8b6a3ecb77bf68d413735f5f5a69f7da8a8c22d70e5f346d86d4ef7312d62da1d6aeaf8a1e9e585c3bcdc58e8b219040cd739e5737e1160ef0c77b9d637f1a06de12bfb204f56bdf627a18b48861c7f4571ca2a2f899a54c8d95d3b8bce179392c0d833d3b9f23e1ce268c5e0fc84ea7cdc7ee4813ee9284ad87ed364d45295195384df08e2cf3ebaf7be6bbc09ed36";
    bytes32 constant DOMAIN = 0x5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed5eed;

    MockUSD usd;
    SeedstakeForwarder fwd;
    CreditVault vault;
    InferenceRegistry reg;
    address user;
    uint256 userKey;
    address node = address(0xA11CE);

    function setUp() public {
        vm.chainId(31337);
        usd = new MockUSD();
        fwd = new SeedstakeForwarder();
        vault = new CreditVault(usd, address(this), address(fwd), DOMAIN);
        reg = new InferenceRegistry(usd, 100e18, 1 days);
        (user, userKey) = makeAddrAndKey("user");
        usd.mint(user, 1000e18);
        vm.prank(user);
        usd.approve(address(vault), type(uint256).max);
        vault.addKey(7, N, 1e18, uint64(block.timestamp + 1 days), uint64(block.timestamp + 7 days));
    }

    function _spend(bytes32 s, bytes memory g) internal pure returns (CreditVault.Spend[] memory out) {
        out = new CreditVault.Spend[](1);
        out[0] = CreditVault.Spend(s, g);
    }

    function test_pythonTokensVerify() public view {
        assertTrue(vault.verify(7, S0, G0, N));
        assertTrue(vault.verify(7, S1, G1, N));
        assertFalse(vault.verify(7, S0, G1, N)); // signature of another serial
    }

    function test_redeemPaysTheBearerOnce() public {
        vm.prank(user);
        vault.deposit(10e18);
        CreditVault.Spend[] memory t = new CreditVault.Spend[](2);
        t[0] = CreditVault.Spend(S0, G0);
        t[1] = CreditVault.Spend(S1, G1);
        vm.prank(node);
        vault.redeem(7, t, node);
        assertEq(usd.balanceOf(node), 2e18);
        assertTrue(vault.isSpent(7, S0));
        vm.expectRevert(abi.encodeWithSelector(CreditVault.AlreadySpent.selector, S0));
        vault.redeem(7, _spend(S0, G0), node);
    }

    function test_rejectsForgedAndExpired() public {
        vm.prank(user);
        vault.deposit(10e18);
        bytes memory bad = G2;
        bad[bad.length - 1] ^= 0x01;
        vm.expectRevert(abi.encodeWithSelector(CreditVault.BadSignature.selector, S2));
        vault.redeem(7, _spend(S2, bad), node);
        vm.expectRevert(CreditVault.UnknownKey.selector);
        vault.redeem(8, _spend(S2, G2), node);
        vm.warp(block.timestamp + 8 days);
        vm.expectRevert(CreditVault.KeyExpired.selector);
        vault.redeem(7, _spend(S2, G2), node);
    }

    function test_cannotPayOutMoreThanWasDeposited() public {
        vm.expectRevert(CreditVault.Insolvent.selector);
        vault.redeem(7, _spend(S0, G0), node);
    }

    function test_onlyIssuerAddsKeys() public {
        vm.prank(user);
        vm.expectRevert();
        vault.addKey(9, N, 1e18, uint64(block.timestamp + 1), uint64(block.timestamp + 2));
        vm.expectRevert(CreditVault.KeyExists.selector);
        vault.addKey(7, N, 1e18, uint64(block.timestamp + 1), uint64(block.timestamp + 2));
    }

    function test_depositThroughTheRelayer() public {
        bytes memory data = abi.encodeCall(CreditVault.deposit, (5e18));
        ERC2771Forwarder.ForwardRequestData memory r = ERC2771Forwarder.ForwardRequestData({
            from: user,
            to: address(vault),
            value: 0,
            gas: 300000,
            deadline: uint48(block.timestamp + 1 hours),
            data: data,
            signature: ""
        });
        bytes32 typeHash = keccak256(
            "ForwardRequest(address from,address to,uint256 value,uint256 gas,uint256 nonce,uint48 deadline,bytes data)"
        );
        bytes32 structHash = keccak256(
            abi.encode(typeHash, r.from, r.to, r.value, r.gas, fwd.nonces(user), r.deadline, keccak256(data))
        );
        (, string memory name, string memory version, uint256 chainId, address vc,,) = fwd.eip712Domain();
        bytes32 ds = keccak256(
            abi.encode(
                keccak256("EIP712Domain(string name,string version,uint256 chainId,address verifyingContract)"),
                keccak256(bytes(name)),
                keccak256(bytes(version)),
                chainId,
                vc
            )
        );
        (uint8 v, bytes32 rr, bytes32 ss) = vm.sign(userKey, keccak256(abi.encodePacked("\x19\x01", ds, structHash)));
        r.signature = abi.encodePacked(rr, ss, v);
        vm.prank(address(0xBEEF)); // the relayer pays the gas
        fwd.execute(r);
        assertEq(vault.deposited(user), 5e18);
        assertEq(usd.balanceOf(address(vault)), 5e18);
    }

    function test_registryLifecycle() public {
        usd.mint(node, 100e18);
        vm.startPrank(node);
        usd.approve(address(reg), 100e18);
        bytes memory kem = new bytes(1184);
        reg.register(keccak256("Qwen2.5-0.5B-Instruct"), "https://node.example/v1", kem, bytes32(0));
        assertEq(reg.nodesFor(keccak256("Qwen2.5-0.5B-Instruct")).length, 1);
        vm.expectRevert(InferenceRegistry.BadKemKey.selector);
        reg.register(bytes32(0), "", new bytes(10), bytes32(0));
        reg.exit();
        assertEq(reg.nodesFor(keccak256("Qwen2.5-0.5B-Instruct")).length, 0);
        vm.expectRevert(InferenceRegistry.Locked.selector);
        reg.withdraw();
        vm.warp(block.timestamp + 1 days);
        reg.withdraw();
        vm.stopPrank();
        assertEq(usd.balanceOf(node), 100e18);
    }
}
