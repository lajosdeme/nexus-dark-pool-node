from web3 import Web3
from web3.middleware import geth_poa_middleware
import os
from dotenv import load_dotenv
import hashlib

load_dotenv()

def test_submit_order():
    w3 = Web3(Web3.HTTPProvider(os.getenv('WEB3_PROVIDER_URL')))
    w3.middleware_onion.inject(geth_poa_middleware, layer=0)
    
    private_key = os.getenv('PRIVATE_KEY')
    account = w3.eth.account.from_key(private_key)
    
    # Contract ABI (minimal)
    contract_abi = [
        {
            "inputs": [{"internalType": "bytes32", "name": "encryptedDetails", "type": "bytes32"}],
            "name": "submitOrder",
            "outputs": [{"internalType": "uint256", "name": "orderId", "type": "uint256"}],
            "stateMutability": "nonpayable",
            "type": "function"
        }
    ]
    
    contract_address = os.getenv('CONTRACT_ADDRESS')
    contract = w3.eth.contract(
        address=Web3.to_checksum_address(contract_address),
        abi=contract_abi
    )
    
    # Create mock encrypted data (keccak256 hash)
    mock_data = Web3.solidity_keccak(
        ['address', 'address', 'uint256', 'uint256', 'uint256'],
        [
            '0xTokenInAddress',
            '0xTokenOutAddress', 
            1000000,
            900000,
            12345  # salt
        ]
    )
    
    # Submit order
    transaction = contract.functions.submitOrder(mock_data).build_transaction({
        'from': account.address,
        'nonce': w3.eth.get_transaction_count(account.address),
        'gas': 200000,
        'gasPrice': w3.eth.gas_price
    })
    
    signed_txn = w3.eth.account.sign_transaction(transaction, private_key)
    tx_hash = w3.eth.send_raw_transaction(signed_txn.rawTransaction)
    
    print(f"Order submitted. TX: {tx_hash.hex()}")

if __name__ == "__main__":
    test_submit_order()