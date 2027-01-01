mod database;
mod routes;

use std::process::ExitCode;
use laravel::Application;

#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

fn main() -> ExitCode {
    Application::configure()
        .with_routing(|routing, _| {
            routing.api(routes::api).health("/up");
        })
        .run()
}
