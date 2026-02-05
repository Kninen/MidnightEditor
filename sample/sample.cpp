// Sample C++ file for syntax highlight testing

#include <iostream>
#include <string>

class Greeter {
public:
    Greeter(const std::string& prefix = "Hi") : prefix_(prefix) {}

    void say(const std::string& who) const {
        std::cout << prefix_ << ", " << who << "!\n";
    }

private:
    std::string prefix_;
};

int main() {
    const int count = 42;
    Greeter g("Hello");
    g.say("C++");
    return 0;
}
