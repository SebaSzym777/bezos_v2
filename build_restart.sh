#!/bin/bash

if [[ $# -eq 0 ]]; then
  echo "Za mało argumentów: -a dla wszystkich kontenerów, lub wybrane nazwy"
  exit 1
fi

# najpierw sprawdz czy -a jest w argsach
for arg in "$@"; do
  if [[ "$arg" == "-a" ]]; then
    docker compose down
    docker compose build
    docker compose up -d
    exit 0
  fi
done

# nie ma -a - restartujemy tylko podane
docker compose down "$@"
docker compose build "$@"
docker compose up -d "$@"

