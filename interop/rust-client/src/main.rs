pub mod testapp {
    tonic::include_proto!("testapp");
}

use testapp::user_service_client::UserServiceClient;
use testapp::{GetUserRequest, User};

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let addr = std::env::args()
        .nth(1)
        .unwrap_or_else(|| "http://127.0.0.1:50061".to_string());

    let mut client = UserServiceClient::connect(addr).await?;

    // --- unary call: get_user ---
    let response = client
        .get_user(GetUserRequest { id: 42 })
        .await?
        .into_inner();

    assert_eq!(response.id, 42, "id mismatch");
    assert_eq!(response.name, "user-42", "name mismatch: got {:?}", response.name);
    println!("get_user OK: {:?}", response);

    // --- unary call: Echo (proves the name= wire override works from a
    //     real, independent client, not just our own make_client) ---
    let echoed = client
        .echo(User { id: 7, name: "from-rust".to_string() })
        .await?
        .into_inner();

    assert_eq!(echoed.id, 7);
    assert_eq!(echoed.name, "from-rust");
    println!("echo OK: {:?}", echoed);

    println!("ALL INTEROP CHECKS PASSED");
    Ok(())
}
