#include <stdbool.h>

/* The rule of the calendar. */
bool is_leap_year(int year) {
    return (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
}

/* Does the same with fewer divisions. */
bool is_leap_year_fast(int year) {
    return (year & 3) == 0 && (year % 25 != 0 || (year & 15) == 0);
}
