package routes

import (
	"strings"

	"go.laravel.com/config"
	"go.laravel.com/db"
	"go.laravel.com/routing"
	"go.laravel.com/web"
)

type user struct {
	ID        int64  `json:"id" db:"id"`
	Name      string `json:"name" db:"name"`
	Email     string `json:"email" db:"email"`
	CreatedAt string `json:"created_at" db:"created_at"`
}

type userInput struct {
	Name  string `json:"name"`
	Email string `json:"email"`
}

type insertedID struct {
	ID int64 `json:"id" db:"id"`
}

func API(route *routing.Router, _ *config.Config) {
	route.Get("/ping", ping)
	route.Get("/users", index)
	route.Post("/users", store)
}

func ping(_ *web.Request) *web.Response {
	return web.JSON(map[string]string{"status": "ok"})
}

func index(r *web.Request) *web.Response {
	users, err := db.Select[user](r, `SELECT id, name, email,
        to_char(created_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"Z"') AS created_at
        FROM users ORDER BY id DESC LIMIT 20`)
	if err != nil {
		return web.Fail(err)
	}
	return web.JSON(users)
}

func store(r *web.Request) *web.Response {
	var input userInput
	if err := r.JSONInto(&input); err != nil || len(input.Name) < 1 || len(input.Name) > 100 ||
		len(input.Email) > 150 || !strings.Contains(input.Email, "@") {
		return web.JSON(map[string]string{"error": "invalid input"}).WithStatus(422)
	}

	inserted, err := db.SelectOne[insertedID](r,
		"INSERT INTO users (name, email) VALUES (?, ?) RETURNING id", input.Name, input.Email)
	if err != nil {
		return web.Fail(err)
	}
	return web.JSON(inserted).WithStatus(201)
}
