use laravel::db;
use laravel::prelude::*;
use serde::Serialize;
use serde_json::json;

#[derive(Serialize, db::FromRow)]
struct User {
    id: i64,
    name: String,
    email: String,
    created_at: String,
}

#[laravel::input]
struct UserInput {
    name: String,
    email: String,
}

pub fn api(route: &mut Router) {
    route.get("/ping", async || Json(json!({"status": "ok"})));
    route.get("/users", index);
    route.post("/users", store);
}

async fn index() -> laravel::Result<Json<Vec<User>>> {
    let users = db::query!(
        r#"SELECT id, name, email,
        to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS created_at
        FROM users ORDER BY id DESC LIMIT 20"#
    )
    .select_as::<User>()
    .await?;
    Ok(Json(users))
}

async fn store(Json(input): Json<UserInput>) -> laravel::Result<Response> {
    if input.name.is_empty() || input.name.len() > 100 ||
        input.email.len() > 150 || !input.email.contains('@') {
        return Ok((StatusCode::UNPROCESSABLE_ENTITY, Json(json!({"error": "invalid input"}))).into_response());
    }
    let name = input.name;
    let email = input.email;
    let id: i64 = db::query!("INSERT INTO users (name, email) VALUES ({name}, {email}) RETURNING id")
        .insert_returning_id()
        .await?
        .or_abort(500)?;
    Ok((StatusCode::CREATED, Json(json!({"id": id}))).into_response())
}
