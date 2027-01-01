<?php

use Illuminate\Http\Request;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Route;

Route::get('/ping', fn () => response()->json(['status' => 'ok']));

Route::get('/users', function () {
    $users = DB::select(<<<'SQL'
        SELECT id, name, email,
            to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS created_at
        FROM users ORDER BY id DESC LIMIT 20
    SQL);
    return response()->json($users);
});

Route::post('/users', function (Request $request) {
    $name = $request->json('name');
    $email = $request->json('email');
    if (!is_string($name) || strlen($name) < 1 || strlen($name) > 100 ||
        !is_string($email) || strlen($email) > 150 || !str_contains($email, '@')) {
        return response()->json(['error' => 'invalid input'], 422);
    }

    $row = DB::selectOne('INSERT INTO users (name, email) VALUES (?, ?) RETURNING id', [$name, $email]);
    return response()->json(['id' => (int) $row->id], 201);
});
