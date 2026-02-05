#!/bin/bash
# Sample shell script for syntax highlight testing

NAME="World"
COUNT=42

echo "Hello, $NAME!"
echo "Count: ${COUNT}"

if [ "$COUNT" -gt 0 ]; then
  for i in 1 2 3; do
    echo "Loop $i"
  done
else
  echo "No count"
fi

function greet() {
  local who=$1
  echo "Hi, $who!"
}

greet "Bash"
export NAME
