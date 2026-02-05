// Sample JavaScript file for syntax highlight testing

const PI = 3.14159;
let count = 42;

function greet(name) {
    return `Hello, ${name}!`;
}

class Greeter {
    constructor(prefix = "Hi") {
        this.prefix = prefix;
    }

    say(who) {
        console.log(`${this.prefix}, ${who}!`);
    }
}

// Loop and conditionals
for (let i = 0; i < 3; i++) {
    if (i % 2 === 0) {
        console.log(greet("World"));
    } else {
        const g = new Greeter();
        g.say("JavaScript");
    }
}

/* Multi-line comment:
   true, false, null
   var, let, const, function, return
*/

export { greet, Greeter };
