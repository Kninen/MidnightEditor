/* Sample C header for syntax highlight testing */

#ifndef SAMPLE_H
#define SAMPLE_H

#ifdef __cplusplus
extern "C" {
#endif

#define VERSION "1.0"
#define MAX_BUFFER 256

typedef struct {
    int id;
    const char *name;
} User;

void greet(const char *name);
int get_count(void);

#ifdef __cplusplus
}
#endif

#endif /* SAMPLE_H */
