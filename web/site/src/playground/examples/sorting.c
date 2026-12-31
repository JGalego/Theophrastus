/* Sorts a hand of cards by value, like most people do. */
void sort(unsigned char *hand, int count) {
    for (int next = 1; next < count; next++) {
        unsigned char card = hand[next];
        int place = next;
        while (place > 0 && hand[place - 1] > card) {
            hand[place] = hand[place - 1];
            place--;
        }
        hand[place] = card;
    }
}
