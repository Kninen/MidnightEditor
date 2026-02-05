/* Sample C file for syntax highlight testing */

#include <stdio.h>
#include <stdlib.h>

#define MAX_SIZE 100

int main(int argc, char *argv[]) {
    int count = 42;
    const char *name = "World";

    if (argc > 1) {
        name = argv[1];
    }

    for (int i = 0; i < 3; i++) {
        printf("Hello, %s!\n", name);
    }

    return 0;
}
